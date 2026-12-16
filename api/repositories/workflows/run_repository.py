"""SQL implementation of `WorkflowRunStore`.

Admin calls filter by `workspace_id`. The worker reaches a run by the id from the queue and reads its workspace from
the row. Ending a run is a conditional write from `running` (or `queued`, for a stop before it started).
"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import CursorResult, delete, func, select, update
from sqlalchemy.orm import Session, sessionmaker

from enums.workflows import NodeRunStatus, WorkflowRunStatus
from libs.caller import AccountId, WorkspaceId
from libs.clock import utcnow
from models import WorkflowNodeRun, WorkflowRun
from services.workflows.contracts import WorkflowId
from services.workflows.run_contracts import (
    NewRun,
    NodeFailedError,
    NodeResult,
    NodeRun,
    RunNotFoundError,
    RunRecord,
    RunSummary,
    WorkflowRunId,
)

OPEN = (WorkflowRunStatus.QUEUED, WorkflowRunStatus.RUNNING, WorkflowRunStatus.WAITING)


class SqlWorkflowRunStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def create(self, workspace_id: WorkspaceId, new: NewRun) -> WorkflowRunId:
        row = WorkflowRun(
            workspace_id=workspace_id,
            workflow_id=new.workflow_id,
            version=new.version,
            trigger=new.trigger,
            status=WorkflowRunStatus.QUEUED,
            graph=dict(new.graph),
            start=dict(new.start),
            started_by=new.started_by,
        )
        with self._sessions.begin() as session:
            session.add(row)
            session.flush()
            return WorkflowRunId(row.id)

    def count_queued(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> int:
        with self._sessions() as session:
            return int(
                session.scalar(
                    select(func.count())
                    .select_from(WorkflowRun)
                    .where(
                        WorkflowRun.workspace_id == workspace_id,
                        WorkflowRun.workflow_id == workflow_id,
                        WorkflowRun.status == WorkflowRunStatus.QUEUED,
                    )
                )
                or 0
            )

    def get(self, workspace_id: WorkspaceId, run_id: WorkflowRunId) -> RunRecord:
        with self._sessions() as session:
            row = session.scalar(
                select(WorkflowRun).where(WorkflowRun.workspace_id == workspace_id, WorkflowRun.id == run_id)
            )
            if row is None:
                raise RunNotFoundError
            return _record(row)

    def load(self, run_id: WorkflowRunId) -> RunRecord | None:
        with self._sessions() as session:
            row = session.get(WorkflowRun, run_id)
            return None if row is None else _record(row)

    def recent(
        self, workspace_id: WorkspaceId, workflow_id: WorkflowId, status: WorkflowRunStatus | None, limit: int
    ) -> list[RunSummary]:
        wanted = select(WorkflowRun).where(
            WorkflowRun.workspace_id == workspace_id, WorkflowRun.workflow_id == workflow_id
        )
        if status is not None:
            wanted = wanted.where(WorkflowRun.status == status)
        with self._sessions() as session:
            rows = session.scalars(wanted.order_by(WorkflowRun.created_at.desc()).limit(limit)).all()
            return [_summary(row) for row in rows]

    def node_runs(self, run_id: WorkflowRunId) -> list[NodeRun]:
        with self._sessions() as session:
            rows = session.scalars(
                select(WorkflowNodeRun).where(WorkflowNodeRun.run_id == run_id).order_by(WorkflowNodeRun.created_at)
            ).all()
            return [_node(row) for row in rows]

    def mark_running(self, run_id: WorkflowRunId) -> bool:
        statement = (
            update(WorkflowRun)
            .where(WorkflowRun.id == run_id, WorkflowRun.status.in_(OPEN))
            .values(status=WorkflowRunStatus.RUNNING)
        )
        with self._sessions.begin() as session:
            return _changed(session, statement) == 1

    def begin_node(self, run: RunRecord, key: str, inputs: Mapping[str, Any]) -> None:
        """One row per (run, key): a worker taking over writes the same row again. Only the worker holding the
        run's lock calls this, and the unique constraint backs that up."""
        now = utcnow()
        with self._sessions.begin() as session:
            row = session.scalar(
                select(WorkflowNodeRun)
                .where(WorkflowNodeRun.run_id == run.summary.id, WorkflowNodeRun.node_key == key)
                .with_for_update()
            )
            if row is None:
                session.add(
                    WorkflowNodeRun(
                        workspace_id=run.workspace_id,
                        run_id=run.summary.id,
                        node_key=key,
                        status=NodeRunStatus.RUNNING,
                        inputs=dict(inputs),
                        attempts=1,
                        started_at=now,
                    )
                )
                return
            row.status, row.inputs, row.attempts = NodeRunStatus.RUNNING, dict(inputs), row.attempts + 1
            row.error_code = row.error_message = row.handle = None

    def rerun_node(self, run_id: WorkflowRunId, key: str) -> None:
        self._update_node(run_id, key, status=NodeRunStatus.RUNNING, waiting_on=None)

    def wait_node(self, run_id: WorkflowRunId, key: str, waiting_on: UUID, outputs: Mapping[str, Any]) -> None:
        now = utcnow()
        with self._sessions.begin() as session:
            session.execute(
                update(WorkflowNodeRun)
                .where(WorkflowNodeRun.run_id == run_id, WorkflowNodeRun.node_key == key)
                .values(status=NodeRunStatus.WAITING, waiting_on=waiting_on, outputs=dict(outputs), updated_at=now)
            )
            session.execute(
                update(WorkflowRun)
                .where(WorkflowRun.id == run_id, WorkflowRun.status == WorkflowRunStatus.RUNNING)
                .values(status=WorkflowRunStatus.WAITING, updated_at=now)
            )

    def run_waiting_on(self, waiting_on: UUID) -> WorkflowRunId | None:
        with self._sessions() as session:
            found = session.scalar(
                select(WorkflowNodeRun.run_id).where(
                    WorkflowNodeRun.waiting_on == waiting_on, WorkflowNodeRun.status == NodeRunStatus.WAITING
                )
            )
            return None if found is None else WorkflowRunId(found)

    def progress_node(self, run_id: WorkflowRunId, key: str, outputs: Mapping[str, Any]) -> None:
        self._update_node(run_id, key, outputs=dict(outputs))

    def finish_node(self, run_id: WorkflowRunId, key: str, result: NodeResult) -> None:
        self._update_node(
            run_id,
            key,
            status=NodeRunStatus.SUCCEEDED,
            handle=result.handle,
            outputs=dict(result.outputs),
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            finished_at=utcnow(),
        )

    def fail_node(self, run_id: WorkflowRunId, key: str, error: NodeFailedError, handle: str | None) -> None:
        self._update_node(
            run_id,
            key,
            status=NodeRunStatus.FAILED,
            handle=handle,
            error_code=error.code,
            error_message=error.message,
            finished_at=utcnow(),
        )

    def _update_node(self, run_id: WorkflowRunId, key: str, **values: Any) -> None:
        with self._sessions.begin() as session:
            session.execute(
                update(WorkflowNodeRun)
                .where(WorkflowNodeRun.run_id == run_id, WorkflowNodeRun.node_key == key)
                .values(**values, updated_at=utcnow())
            )

    def skip_nodes(self, run: RunRecord, keys: Sequence[str]) -> None:
        now = utcnow()
        with self._sessions.begin() as session:
            for key in keys:
                session.add(
                    WorkflowNodeRun(
                        workspace_id=run.workspace_id,
                        run_id=run.summary.id,
                        node_key=key,
                        status=NodeRunStatus.SKIPPED,
                        finished_at=now,
                    )
                )

    def add_working_ms(self, run_id: WorkflowRunId, ms: int) -> None:
        with self._sessions.begin() as session:
            session.execute(
                update(WorkflowRun)
                .where(WorkflowRun.id == run_id)
                .values(working_ms=WorkflowRun.working_ms + max(ms, 0))
            )

    def finish(
        self,
        run_id: WorkflowRunId,
        status: WorkflowRunStatus,
        outputs: Mapping[str, Any],
        error: NodeFailedError | None = None,
    ) -> bool:
        statement = (
            update(WorkflowRun)
            .where(WorkflowRun.id == run_id, WorkflowRun.status.in_(OPEN))
            .values(
                status=status,
                outputs=dict(outputs),
                error_code=error.code if error else None,
                error_message=error.message if error else None,
                finished_at=utcnow(),
            )
        )
        with self._sessions.begin() as session:
            return _changed(session, statement) == 1

    def has_open(self, workflow_id: WorkflowId) -> bool:
        with self._sessions() as session:
            found = session.scalar(
                select(WorkflowRun.id)
                .where(WorkflowRun.workflow_id == workflow_id, WorkflowRun.status.in_(OPEN))
                .limit(1)
            )
            return found is not None

    def forget_before(self, cutoff: datetime) -> int:
        statement = delete(WorkflowRun).where(WorkflowRun.finished_at.is_not(None), WorkflowRun.finished_at < cutoff)
        with self._sessions.begin() as session:
            return _changed(session, statement)

    def request_stop(self, workspace_id: WorkspaceId, run_id: WorkflowRunId) -> None:
        with self._sessions.begin() as session:
            row = session.scalar(
                select(WorkflowRun)
                .where(WorkflowRun.workspace_id == workspace_id, WorkflowRun.id == run_id)
                .with_for_update()
            )
            if row is None:
                raise RunNotFoundError
            if row.status in OPEN:
                row.stop_requested = True
            if row.status is WorkflowRunStatus.QUEUED:
                row.status, row.finished_at = WorkflowRunStatus.STOPPED, utcnow()


def _changed(session: Session, statement: Any) -> int:
    return cast(CursorResult[Any], session.execute(statement)).rowcount


def _summary(row: WorkflowRun) -> RunSummary:
    return RunSummary(
        id=WorkflowRunId(row.id),
        workflow_id=WorkflowId(row.workflow_id),
        version=row.version,
        trigger=row.trigger,
        status=row.status,
        started_by=AccountId(row.started_by) if row.started_by else None,
        created_at=row.created_at,
        finished_at=row.finished_at,
        working_ms=row.working_ms,
        error_code=row.error_code,
    )


def _record(row: WorkflowRun) -> RunRecord:
    return RunRecord(
        summary=_summary(row),
        workspace_id=WorkspaceId(row.workspace_id),
        graph=dict(row.graph),
        start=dict(row.start),
        outputs=dict(row.outputs),
        error_message=row.error_message,
        stop_requested=row.stop_requested,
    )


def _node(row: WorkflowNodeRun) -> NodeRun:
    return NodeRun(
        key=row.node_key,
        status=row.status,
        handle=row.handle,
        inputs=dict(row.inputs),
        outputs=dict(row.outputs),
        error_code=row.error_code,
        error_message=row.error_message,
        attempts=row.attempts,
        started_at=row.started_at,
        finished_at=row.finished_at,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
    )
