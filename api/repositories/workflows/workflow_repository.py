"""SQL implementation of `WorkflowStore`. Every statement filters by `workspace_id`."""

from collections.abc import Mapping
from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import AccountId, WorkspaceId
from libs.clock import utcnow
from models import Workflow, WorkflowVersion
from services.workflows.contracts import (
    NewWorkflow,
    NotPublishedError,
    VersionNotFoundError,
    VersionRecord,
    VersionSummary,
    WorkflowId,
    WorkflowNameTakenError,
    WorkflowNotFoundError,
    WorkflowRecord,
    WorkflowSummary,
)

PUBLISH_ATTEMPTS = 3
"""Two publishes at once pick the same next number; the loser tries again with the next one."""


class SqlWorkflowStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def all(self, workspace_id: WorkspaceId) -> list[WorkflowSummary]:
        with self._sessions() as session:
            rows = session.scalars(
                select(Workflow).where(Workflow.workspace_id == workspace_id).order_by(Workflow.name)
            ).all()
            return [_summary(row) for row in rows]

    def create(self, workspace_id: WorkspaceId, new: NewWorkflow) -> WorkflowRecord:
        row = Workflow(
            workspace_id=workspace_id,
            name=new.name,
            description=new.description,
            draft=dict(new.draft),
            created_by=new.created_by,
        )
        try:
            with self._sessions.begin() as session:
                session.add(row)
                session.flush()
                return _record(row)
        except IntegrityError as error:
            raise WorkflowNameTakenError from error

    def get(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> WorkflowRecord:
        with self._sessions() as session:
            return _record(_row(session, workspace_id, workflow_id))

    def rename(self, workspace_id: WorkspaceId, workflow_id: WorkflowId, name: str, description: str) -> None:
        try:
            with self._sessions.begin() as session:
                row = _row(session, workspace_id, workflow_id)
                row.name, row.description = name, description
        except IntegrityError as error:
            raise WorkflowNameTakenError from error

    def save_draft(self, workspace_id: WorkspaceId, workflow_id: WorkflowId, draft: Mapping[str, Any]) -> datetime:
        saved_at = utcnow()
        with self._sessions.begin() as session:
            statement = (
                update(Workflow)
                .where(Workflow.workspace_id == workspace_id, Workflow.id == workflow_id)
                .values(draft=dict(draft), draft_updated_at=saved_at, updated_at=saved_at)
            )
            if _changed(session, statement) == 0:
                raise WorkflowNotFoundError
        return saved_at

    def publish(
        self, workspace_id: WorkspaceId, workflow_id: WorkflowId, graph: Mapping[str, Any], by: AccountId
    ) -> VersionSummary:
        for attempt in range(PUBLISH_ATTEMPTS):
            try:
                return self._publish(workspace_id, workflow_id, graph, by)
            except IntegrityError:
                if attempt == PUBLISH_ATTEMPTS - 1:
                    raise
        raise AssertionError  # pragma: no cover - the loop returns or raises

    def _publish(
        self, workspace_id: WorkspaceId, workflow_id: WorkflowId, graph: Mapping[str, Any], by: AccountId
    ) -> VersionSummary:
        with self._sessions.begin() as session:
            row = _row(session, workspace_id, workflow_id)
            latest = session.scalar(
                select(func.max(WorkflowVersion.version)).where(WorkflowVersion.workflow_id == workflow_id)
            )
            version = WorkflowVersion(
                workspace_id=workspace_id,
                workflow_id=workflow_id,
                version=(latest or 0) + 1,
                graph=dict(graph),
                published_by=by,
            )
            session.add(version)
            session.flush()
            row.published_version = version.version
            return _version_summary(version)

    def versions(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> list[VersionSummary]:
        with self._sessions() as session:
            rows = session.scalars(
                select(WorkflowVersion)
                .where(WorkflowVersion.workspace_id == workspace_id, WorkflowVersion.workflow_id == workflow_id)
                .order_by(WorkflowVersion.version.desc())
            ).all()
            return [_version_summary(row) for row in rows]

    def version(self, workspace_id: WorkspaceId, workflow_id: WorkflowId, version: int) -> VersionRecord:
        with self._sessions() as session:
            row = session.scalar(
                select(WorkflowVersion).where(
                    WorkflowVersion.workspace_id == workspace_id,
                    WorkflowVersion.workflow_id == workflow_id,
                    WorkflowVersion.version == version,
                )
            )
            if row is None:
                raise VersionNotFoundError
            return VersionRecord(summary=_version_summary(row), graph=dict(row.graph))

    def set_enabled(self, workspace_id: WorkspaceId, workflow_id: WorkflowId, enabled: bool) -> None:
        with self._sessions.begin() as session:
            wanted = update(Workflow).where(Workflow.workspace_id == workspace_id, Workflow.id == workflow_id)
            if enabled:
                wanted = wanted.where(Workflow.published_version.is_not(None))
            if _changed(session, wanted.values(enabled=enabled)) == 0:
                _row(session, workspace_id, workflow_id)
                raise NotPublishedError

    def delete(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> None:
        with self._sessions.begin() as session:
            statement = delete(Workflow).where(Workflow.workspace_id == workspace_id, Workflow.id == workflow_id)
            if _changed(session, statement) == 0:
                raise WorkflowNotFoundError


def _changed(session: Session, statement: Any) -> int:
    return cast(CursorResult[Any], session.execute(statement)).rowcount


def _row(session: Session, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> Workflow:
    row = session.scalar(select(Workflow).where(Workflow.workspace_id == workspace_id, Workflow.id == workflow_id))
    if row is None:
        raise WorkflowNotFoundError
    return row


def _summary(row: Workflow) -> WorkflowSummary:
    return WorkflowSummary(
        id=WorkflowId(row.id),
        name=row.name,
        description=row.description,
        enabled=row.enabled,
        published_version=row.published_version,
        updated_at=row.updated_at,
    )


def _record(row: Workflow) -> WorkflowRecord:
    return WorkflowRecord(summary=_summary(row), draft=dict(row.draft), draft_updated_at=row.draft_updated_at)


def _version_summary(row: WorkflowVersion) -> VersionSummary:
    return VersionSummary(
        version=row.version,
        published_by=AccountId(row.published_by) if row.published_by else None,
        published_at=row.created_at,
    )
