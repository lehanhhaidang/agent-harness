"""SQL implementation of `WorkflowRunStore`.

Admin calls filter by `workspace_id`. The worker reaches a run by the id from the queue and reads its workspace from
the row. Ending a run is a conditional write from `running` (or `queued`, for a stop before it started).
"""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, replace
from datetime import datetime
from itertools import starmap
from typing import Any, cast
from uuid import UUID

from sqlalchemy import CursorResult, delete, func, or_, select, update
from sqlalchemy.orm import Session, aliased, sessionmaker

from enums.workflows import NodeRunStatus, RunTrigger, WorkflowRequestStatus, WorkflowRunStatus
from libs.caller import AccountId, WorkspaceId
from libs.clock import utcnow
from models import WorkflowClaim, WorkflowMark, WorkflowNodeRun, WorkflowRequest, WorkflowRun
from models.workflows import Workflow
from models.workflows import WorkflowNodeAttempt as History
from models.workflows import WorkflowPin as Fixture
from repositories.workspace_access import workspace_open
from services.workflows.contracts import WorkflowId
from services.workflows.reports import Report
from services.workflows.run_contracts import (
    SILENT,
    TERMINAL,
    AlreadyQueuedError,
    Attempt,
    NewRun,
    NodeFailedError,
    NodeResult,
    NodeRun,
    NodeState,
    Pin,
    PinOwner,
    Reply,
    RunFilter,
    RunNotFoundError,
    RunRecord,
    RunSummary,
    StoredResult,
    UnknownAction,
    WorkflowRunId,
)

Child = aliased(WorkflowRun)
STILL_WAITS = (NodeRunStatus.WAITING, NodeRunStatus.STOPPED)
"""Steps whose `waiting_on` may still go on by itself: a step closed with its run keeps naming it, so stopping it
can be tried again."""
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
            status=WorkflowRunStatus.SKIPPED if new.skipped else WorkflowRunStatus.QUEUED,
            error_code=new.skipped,
            finished_at=utcnow() if new.skipped else None,
            graph=dict(new.graph),
            execution=dict(new.execution),
            report=new.report.to_dict() if new.report else {},
            report_pending=new.report is not None,
            start=dict(new.start),
            started_by=new.started_by,
        )
        with self._sessions.begin() as session:
            if new.reserved_id is not None:
                session.execute(
                    select(Workflow.id)
                    .where(Workflow.id == new.workflow_id, Workflow.workspace_id == workspace_id)
                    .with_for_update()
                ).scalar_one()
                if session.get(WorkflowRun, new.reserved_id) is not None:
                    raise AlreadyQueuedError
                row.id = new.reserved_id
            session.add(row)
            session.flush()
            return WorkflowRunId(row.id)

    def unresolved(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> list[UnknownAction]:
        with self._sessions() as session:
            rows = session.execute(
                select(History.run_id, History.node_key, History.updated_at)
                .join(WorkflowRun, WorkflowRun.id == History.run_id)
                .where(
                    WorkflowRun.workflow_id == workflow_id,
                    WorkflowRun.workspace_id == workspace_id,
                    History.workspace_id == workspace_id,
                    History.error_code.in_(("tool_outcome_unknown", "delivery_outcome_unknown")),
                    History.resolved_at.is_(None),
                )
                .order_by(History.created_at)
            )
            return [UnknownAction(WorkflowRunId(run), key, at) for run, key, at in rows]

    def reconcile(self, workspace_id: WorkspaceId, run_id: WorkflowRunId, key: str, resolution: dict[str, Any]) -> bool:
        with self._sessions.begin() as session:
            statement = (
                update(History)
                .where(
                    History.workspace_id == workspace_id,
                    History.run_id == run_id,
                    History.node_key == key,
                    History.error_code.in_(("tool_outcome_unknown", "delivery_outcome_unknown")),
                    History.resolved_at.is_(None),
                )
                .values(resolution=resolution, resolved_at=utcnow())
            )
            return _changed(session, statement) == 1

    def attempts(self, workspace_id: WorkspaceId, run_id: WorkflowRunId) -> list[Attempt]:
        with self._sessions() as session:
            rows = session.scalars(
                select(History)
                .where(History.workspace_id == workspace_id, History.run_id == run_id)
                .order_by(History.created_at, History.id)
            )
            return [
                Attempt(
                    r.node_key,
                    r.attempt,
                    r.source,
                    r.status,
                    r.inputs,
                    r.outputs,
                    r.ports,
                    r.created_at,
                    r.finished_at,
                    r.error_code,
                    r.error_message,
                )
                for r in rows
            ]

    def pins(self, owner: PinOwner) -> list[Pin]:
        with self._sessions() as session:
            rows = session.scalars(select(Fixture).where(*_owner(owner)).order_by(Fixture.node_key, Fixture.handle))
            return [Pin(r.node_key, r.handle, r.signature, r.outputs, r.updated_at, r.source_run_id) for r in rows]

    def latest_results(self, owner: PinOwner, runs: int) -> dict[str, StoredResult]:
        row = WorkflowNodeRun
        recent = (
            select(WorkflowRun.id)
            .where(
                WorkflowRun.workspace_id == owner.workspace_id,
                WorkflowRun.workflow_id == owner.workflow_id,
                WorkflowRun.trigger == RunTrigger.TEST,
                WorkflowRun.started_by == owner.account_id,
            )
            .order_by(WorkflowRun.created_at.desc())
            .limit(runs)
        )
        with self._sessions() as session:
            run_ids = session.scalars(recent).all()
            # Newest per node first, without the data, so that only the rows used are read in full.
            found = session.execute(
                select(row.node_key, row.id)
                .where(
                    row.run_id.in_(run_ids),
                    row.signature.is_not(None),
                    row.status.in_((NodeRunStatus.SUCCEEDED, NodeRunStatus.SKIPPED)),
                )
                .order_by(row.finished_at)
            )
            newest = {key: identifier for key, identifier in found}  # noqa: C416 - later rows win
            rows = session.scalars(select(row).where(row.id.in_(newest.values()))).all()
            return {item.node_key: _stored(item) for item in rows}

    def put_pin(self, owner: PinOwner, pin: Pin) -> None:
        with self._sessions.begin() as session:
            session.execute(
                select(Workflow.id)
                .where(Workflow.workspace_id == owner.workspace_id, Workflow.id == owner.workflow_id)
                .with_for_update()
            ).scalar_one()
            session.execute(
                delete(Fixture).where(*_owner(owner), Fixture.node_key == pin.key, Fixture.handle == pin.handle)
            )
            session.add(
                Fixture(
                    workspace_id=owner.workspace_id,
                    workflow_id=owner.workflow_id,
                    account_id=owner.account_id,
                    node_key=pin.key,
                    handle=pin.handle,
                    signature=pin.signature,
                    source_run_id=pin.source_run_id,
                    outputs=pin.outputs,
                )
            )

    def delete_pin(self, owner: PinOwner, key: str, handle: str) -> None:
        with self._sessions.begin() as session:
            session.execute(delete(Fixture).where(*_owner(owner), Fixture.node_key == key, Fixture.handle == handle))

    def due(self, now: datetime, limit: int) -> list[WorkflowRunId]:
        with self._sessions() as session:
            ids = session.scalars(
                select(WorkflowNodeRun.run_id)
                .join(WorkflowRun, WorkflowRun.id == WorkflowNodeRun.run_id)
                .where(
                    WorkflowNodeRun.wake_at <= now,
                    WorkflowNodeRun.status == NodeRunStatus.WAITING,
                    WorkflowRun.status == WorkflowRunStatus.WAITING,
                    workspace_open(WorkflowRun.workspace_id),
                )
                .order_by(WorkflowNodeRun.wake_at)
                .limit(limit)
            )
            return [WorkflowRunId(i) for i in ids]

    def requeue(self, before: datetime, limit: int) -> list[WorkflowRunId]:
        with self._sessions.begin() as session:
            rows = session.scalars(
                select(WorkflowRun)
                .where(WorkflowRun.status == WorkflowRunStatus.QUEUED, WorkflowRun.updated_at < before)
                .order_by(WorkflowRun.updated_at)
                .limit(limit)
                .with_for_update(skip_locked=True)
            ).all()
            for row in rows:
                row.updated_at = utcnow()
            return [WorkflowRunId(row.id) for row in rows]

    def count_queued(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> int:
        with self._sessions() as session:
            return (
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
            record = _record(row)
            return replace(record, summary=_with_tokens(session, [record.summary])[0])

    def load(self, run_id: WorkflowRunId) -> RunRecord | None:
        with self._sessions() as session:
            row = session.get(WorkflowRun, run_id)
            return None if row is None else _record(row)

    def recent(
        self, workspace_id: WorkspaceId, workflow_id: WorkflowId, wanted: RunFilter, limit: int
    ) -> list[RunSummary]:
        conditions = [WorkflowRun.workspace_id == workspace_id, WorkflowRun.workflow_id == workflow_id]
        if wanted.status is not None:
            conditions.append(WorkflowRun.status == wanted.status)
        if wanted.trigger is not None:
            conditions.append(WorkflowRun.trigger == wanted.trigger)
        if wanted.error_code is not None:
            conditions.append(WorkflowRun.error_code == wanted.error_code)
        if wanted.since is not None:
            conditions.append(WorkflowRun.created_at >= wanted.since)
        statement = select(WorkflowRun).where(*conditions).order_by(WorkflowRun.created_at.desc()).limit(limit)
        with self._sessions() as session:
            return _with_tokens(session, [_summary(row) for row in session.scalars(statement)])

    def node_runs(self, run_id: WorkflowRunId, prefix: str | None = None) -> list[NodeRun]:
        key = WorkflowNodeRun.node_key
        wanted = select(WorkflowNodeRun).where(WorkflowNodeRun.run_id == run_id)
        if prefix is not None:
            wanted = wanted.where(key.startswith(prefix, autoescape=True) if prefix else ~key.contains(":"))
        with self._sessions() as session:
            rows = session.scalars(wanted.order_by(WorkflowNodeRun.created_at)).all()
            return [_node(row) for row in rows]

    def node_states(self, run_id: WorkflowRunId) -> list[NodeState]:
        row = WorkflowNodeRun
        columns = (
            row.node_key,
            row.status,
            row.handle,
            row.item_counts,
            row.attempts,
            row.error_code,
            row.started_at,
            row.finished_at,
        )
        with self._sessions() as session:
            found = session.execute(select(*columns).where(row.run_id == run_id).order_by(row.created_at))
            return list(starmap(NodeState, found))

    def node_run(self, run_id: WorkflowRunId, key: str) -> NodeRun | None:
        with self._sessions() as session:
            row = session.scalar(
                select(WorkflowNodeRun).where(WorkflowNodeRun.run_id == run_id, WorkflowNodeRun.node_key == key)
            )
            return None if row is None else _node(row)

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
            if row is not None:
                _attempt(
                    session, run.summary.id, key, status=NodeRunStatus.FAILED, error_code="interrupted", finished_at=now
                )
            session.add(
                History(
                    workspace_id=run.workspace_id,
                    run_id=run.summary.id,
                    node_key=key,
                    attempt=1 if row is None else row.attempts + 1,
                    source=run.execution.get("sources", {}).get(key, "live"),
                    status=NodeRunStatus.RUNNING,
                    inputs=dict(inputs),
                )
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
                        signature=run.execution.get("signatures", {}).get(key),
                    )
                )
                return
            row.status, row.inputs, row.attempts = NodeRunStatus.RUNNING, dict(inputs), row.attempts + 1
            row.error_code = row.error_message = row.handle = row.wake_at = None

    def rerun_node(self, run_id: WorkflowRunId, key: str) -> None:
        self._update_node(run_id, key, status=NodeRunStatus.RUNNING, waiting_on=None, wake_at=None)

    def wait_node(self, run_id: WorkflowRunId, key: str, waiting_on: UUID | None, outputs: Mapping[str, Any]) -> None:
        with self._sessions.begin() as session:
            _attempt(session, run_id, key, status=NodeRunStatus.WAITING, outputs=dict(outputs))
            _wait(session, run_id, key, outputs, waiting_on=waiting_on)

    def retry_node(self, run_id: WorkflowRunId, key: str, error: NodeFailedError, outputs: Mapping[str, Any]) -> None:
        reason = {"error_code": error.code, "error_message": error.message}
        with self._sessions.begin() as session:
            _attempt(session, run_id, key, status=NodeRunStatus.FAILED, finished_at=utcnow(), **reason)
            _wait(session, run_id, key, outputs, waiting_on=None, **reason)

    def run_waiting_on(self, waiting_on: UUID) -> WorkflowRunId | None:
        with self._sessions() as session:
            found = session.scalar(
                select(WorkflowNodeRun.run_id).where(
                    WorkflowNodeRun.waiting_on == waiting_on, WorkflowNodeRun.status == NodeRunStatus.WAITING
                )
            )
            return None if found is None else WorkflowRunId(found)

    def overdue_parents(self, limit: int) -> list[WorkflowRunId]:
        ended = (
            select(WorkflowNodeRun.id)
            .join(Child, Child.id == WorkflowNodeRun.waiting_on)
            .where(
                WorkflowNodeRun.run_id == WorkflowRun.id,
                WorkflowNodeRun.status == NodeRunStatus.WAITING,
                Child.status.in_(TERMINAL),
            )
            .exists()
        )
        with self._sessions() as session:
            ids = session.scalars(
                select(WorkflowRun.id)
                .where(
                    WorkflowRun.status == WorkflowRunStatus.WAITING,
                    or_(ended, WorkflowRun.stop_requested),
                    workspace_open(WorkflowRun.workspace_id),
                )
                .order_by(WorkflowRun.updated_at)
                .limit(limit)
            )
            return [WorkflowRunId(i) for i in ids]

    def open_children(self, run_id: WorkflowRunId) -> list[WorkflowRunId]:
        with self._sessions() as session:
            ids = session.scalars(
                select(WorkflowRun.id)
                .join(WorkflowNodeRun, WorkflowNodeRun.waiting_on == WorkflowRun.id)
                .where(
                    WorkflowNodeRun.run_id == run_id,
                    WorkflowNodeRun.status.in_(STILL_WAITS),
                    WorkflowRun.status.in_(OPEN),
                )
            )
            return [WorkflowRunId(i) for i in ids]

    def waited_on(self, run_id: WorkflowRunId) -> dict[str, UUID]:
        row = WorkflowNodeRun
        with self._sessions() as session:
            found = session.execute(
                select(row.node_key, row.waiting_on).where(
                    row.run_id == run_id, row.waiting_on.is_not(None), row.status.in_(STILL_WAITS)
                )
            )
            return {key: waiting_on for key, waiting_on in found if waiting_on is not None}

    def progress_node(self, run_id: WorkflowRunId, key: str, outputs: Mapping[str, Any]) -> None:
        self._update_node(run_id, key, outputs=dict(outputs))

    def reply(self, run_id: WorkflowRunId, step: str, reply: Reply) -> bool:
        with self._sessions.begin() as session:
            row = session.scalar(select(WorkflowRun).where(WorkflowRun.id == run_id).with_for_update())
            if row is None:
                return False
            stored = row.response or {"by": step, **asdict(reply)}
            row.response = stored
            return stored["by"] == step

    def replied(self, run_id: WorkflowRunId) -> Reply | None:
        with self._sessions() as session:
            stored = session.scalar(select(WorkflowRun.response).where(WorkflowRun.id == run_id))
            return Reply(**{key: value for key, value in stored.items() if key != "by"}) if stored else None

    def finish_node(self, run_id: WorkflowRunId, key: str, result: NodeResult) -> None:
        self._update_node(
            run_id,
            key,
            status=NodeRunStatus.SUCCEEDED,
            handle=result.handle,
            ports=dict(result.ports),
            item_counts=result.item_counts(),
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
            **({} if error.outputs is None else {"outputs": dict(error.outputs)}),
        )

    def _update_node(self, run_id: WorkflowRunId, key: str, **values: Any) -> None:
        with self._sessions.begin() as session:
            _attempt(session, run_id, key, **values)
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
                        signature=run.execution.get("signatures", {}).get(key),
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
        *,
        release: bool = False,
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
                notify_pending=WorkflowRun.trigger.not_in(SILENT) if status == WorkflowRunStatus.FAILED else False,
            )
        )
        with self._sessions.begin() as session:
            if _changed(session, statement) != 1:
                return False
            _close_steps(session, run_id)
            _settle(session, run_id, status, release=release)
            return True

    def settle_claims(self, run_id: WorkflowRunId, status: WorkflowRunStatus, *, release: bool) -> None:
        with self._sessions.begin() as session:
            _settle(session, run_id, status, release=release)

    def unnotified(self, before: datetime, limit: int) -> list[WorkflowRunId]:
        with self._sessions() as session:
            ids = session.scalars(
                select(WorkflowRun.id)
                .where(WorkflowRun.notify_pending, WorkflowRun.finished_at < before)
                .order_by(WorkflowRun.finished_at)
                .limit(limit)
            )
            return [WorkflowRunId(i) for i in ids]

    def mark_notified(self, run_id: WorkflowRunId) -> None:
        with self._sessions.begin() as session:
            session.execute(update(WorkflowRun).where(WorkflowRun.id == run_id).values(notify_pending=False))

    def request_report(self, run_id: WorkflowRunId, report: Report) -> bool:
        with self._sessions.begin() as session:
            row = session.scalar(select(WorkflowRun).where(WorkflowRun.id == run_id).with_for_update())
            if row is None or (row.status in TERMINAL and not row.report):
                return False
            if not row.report:
                row.report, row.report_pending = report.to_dict(), True
            return True

    def set_report(self, run_id: WorkflowRunId, report: Report) -> None:
        with self._sessions.begin() as session:
            session.execute(
                update(WorkflowRun)
                .where(WorkflowRun.id == run_id, WorkflowRun.report_pending)
                .values(report=report.to_dict())
            )

    def answering(self, run_id: WorkflowRunId) -> tuple[WorkflowRunId, Report] | None:
        with self._sessions() as session:
            row = session.get(WorkflowRun, run_id)
            while row is not None and (parent := row.execution.get("parent_id")):
                row = session.get(WorkflowRun, UUID(parent))
            if row is None or not row.report_pending:
                return None
            report = Report.from_dict(row.report)
            return (WorkflowRunId(row.id), report) if report.chat_run_id else None

    def run_for_chat(self, chat_run_id: UUID) -> tuple[WorkspaceId, WorkflowRunId] | None:
        statement = select(WorkflowRun.workspace_id, WorkflowRun.id).where(
            WorkflowRun.report_pending, WorkflowRun.report["chat_run_id"].as_string() == str(chat_run_id)
        )
        with self._sessions() as session:
            found = session.execute(statement).first()
            return (WorkspaceId(found[0]), WorkflowRunId(found[1])) if found else None

    def unreported(self, before: datetime, limit: int) -> list[WorkflowRunId]:
        with self._sessions() as session:
            ids = session.scalars(
                select(WorkflowRun.id)
                .where(WorkflowRun.report_pending, WorkflowRun.finished_at < before)
                .order_by(WorkflowRun.finished_at)
                .limit(limit)
            )
            return [WorkflowRunId(i) for i in ids]

    def mark_reported(self, run_id: WorkflowRunId) -> None:
        with self._sessions.begin() as session:
            session.execute(update(WorkflowRun).where(WorkflowRun.id == run_id).values(report_pending=False))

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
            session.execute(delete(Fixture).where(Fixture.updated_at < cutoff))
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
            if row.status in {WorkflowRunStatus.QUEUED, WorkflowRunStatus.WAITING}:
                row.status, row.finished_at = WorkflowRunStatus.STOPPED, utcnow()
                session.flush()
                _close_steps(session, run_id)


def _owner(owner: PinOwner) -> tuple[Any, ...]:
    return (
        Fixture.workspace_id == owner.workspace_id,
        Fixture.workflow_id == owner.workflow_id,
        Fixture.account_id == owner.account_id,
    )


def _wait(session: Session, run_id: WorkflowRunId, key: str, outputs: Mapping[str, Any], **values: Any) -> None:
    now = utcnow()
    due = datetime.fromisoformat(outputs["resume_at"]) if outputs.get("resume_at") else None
    session.execute(
        update(WorkflowNodeRun)
        .where(WorkflowNodeRun.run_id == run_id, WorkflowNodeRun.node_key == key)
        .values(status=NodeRunStatus.WAITING, wake_at=due, outputs=dict(outputs), updated_at=now, **values)
    )
    session.execute(
        update(WorkflowRun)
        .where(WorkflowRun.id == run_id, WorkflowRun.status == WorkflowRunStatus.RUNNING)
        .values(status=WorkflowRunStatus.WAITING, updated_at=now)
    )


def _close_steps(session: Session, run_id: WorkflowRunId) -> None:
    """Nothing of an ended run goes on: its open steps stop, and nobody can answer what it asked."""
    now = utcnow()
    session.execute(
        update(WorkflowNodeRun)
        .where(
            WorkflowNodeRun.run_id == run_id,
            WorkflowNodeRun.status.in_((NodeRunStatus.RUNNING, NodeRunStatus.WAITING)),
        )
        .values(status=NodeRunStatus.STOPPED, finished_at=now, wake_at=None, updated_at=now)
    )
    session.execute(
        update(History)
        .where(History.run_id == run_id, History.finished_at.is_(None))
        .values(status=NodeRunStatus.STOPPED, finished_at=now)
    )
    session.execute(
        update(WorkflowRequest)
        .where(WorkflowRequest.run_id == run_id, WorkflowRequest.status == WorkflowRequestStatus.PENDING)
        .values(status=WorkflowRequestStatus.CANCELLED, decided_by="run_ended", decided_at=now)
    )


def _attempt(session: Session, run_id: WorkflowRunId, key: str, **values: Any) -> None:
    fields = {"status", "outputs", "ports", "error_code", "error_message", "finished_at"}
    session.execute(
        update(History)
        .where(History.run_id == run_id, History.node_key == key, History.finished_at.is_(None))
        .values(**{k: v for k, v in values.items() if k in fields})
    )


def _settle(session: Session, run_id: WorkflowRunId, status: WorkflowRunStatus, *, release: bool) -> None:
    workspace = select(WorkflowRun.workspace_id).where(WorkflowRun.id == run_id).scalar_subquery()
    pending = (
        WorkflowClaim.run_id == run_id,
        WorkflowClaim.state == "pending",
        WorkflowClaim.workspace_id == workspace,
    )
    mark = update(WorkflowMark).where(WorkflowMark.pending_run_id == run_id)
    done = {"pending_value": None, "pending_run_id": None}
    if release and status != WorkflowRunStatus.SUCCEEDED:
        session.execute(mark.values(**done))
        session.execute(delete(WorkflowClaim).where(*pending))
        return
    state = "confirmed" if status == WorkflowRunStatus.SUCCEEDED else "uncertain"
    session.execute(update(WorkflowClaim).where(*pending).values(state=state))
    session.execute(mark.values(value=WorkflowMark.pending_value, **done))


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


def _with_tokens(session: Session, runs: list[RunSummary]) -> list[RunSummary]:
    row = WorkflowNodeRun
    totals = {
        run_id: {"input_tokens": given, "output_tokens": answered}
        for run_id, given, answered in session.execute(
            select(row.run_id, func.sum(row.input_tokens), func.sum(row.output_tokens))
            .where(row.run_id.in_([run.id for run in runs]))
            .group_by(row.run_id)
        )
    }
    return [replace(run, **totals.get(run.id, {})) for run in runs]


def _record(row: WorkflowRun) -> RunRecord:
    return RunRecord(
        summary=_summary(row),
        workspace_id=WorkspaceId(row.workspace_id),
        graph=dict(row.graph),
        execution=dict(row.execution),
        report=Report.from_dict(row.report) if row.report_pending else None,
        start=dict(row.start),
        outputs=dict(row.outputs),
        error_message=row.error_message,
        stop_requested=row.stop_requested,
    )


def _stored(row: WorkflowNodeRun) -> StoredResult:
    finished = row.finished_at or row.updated_at
    return StoredResult(
        run_id=row.run_id,
        signature=row.signature or "",
        skipped=row.status is NodeRunStatus.SKIPPED,
        ports=dict(row.ports) or {row.handle or "out": dict(row.outputs)},
        started_at=row.started_at or finished,
        finished_at=finished,
    )


def _node(row: WorkflowNodeRun) -> NodeRun:
    return NodeRun(
        key=row.node_key,
        status=row.status,
        handle=row.handle,
        ports=dict(row.ports),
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
