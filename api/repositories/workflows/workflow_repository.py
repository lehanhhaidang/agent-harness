"""SQL implementation of `WorkflowStore`. Every statement filters by `workspace_id`."""

import secrets
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, and_, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from domain.workflows.graph import triggers_of
from enums.apps import AppUseKind
from enums.tools import ToolSource
from enums.workflows import RunTrigger, WorkflowRunStatus
from libs.caller import AccountId, AdminCaller, WorkspaceId
from libs.clock import utcnow
from models import (
    App,
    AppToolAttachment,
    Deployment,
    DeploymentWorkflow,
    Workflow,
    WorkflowRun,
    WorkflowTool,
    WorkflowVersion,
)
from repositories.tool_policy.attachment_repository import detach_source
from repositories.workspace_access import workspace_open
from services.workflows.contracts import (
    DraftConflictError,
    LastRun,
    NewWorkflow,
    NotPublishedError,
    TokenUse,
    TriggerTarget,
    VersionNotFoundError,
    VersionRecord,
    VersionSummary,
    WorkflowId,
    WorkflowInUseError,
    WorkflowNameTakenError,
    WorkflowNotFoundError,
    WorkflowRecord,
    WorkflowSummary,
    WorkflowUse,
)
from services.workflows.packages import PackageError, Receipt

TOKEN_BYTES = 24
"""32 URL-safe characters."""
PUBLISH_ATTEMPTS = 3
"""Two publishes at once pick the same next number; the loser tries again with the next one."""


class SqlWorkflowStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def import_once(self, caller: AdminCaller, new: NewWorkflow, receipt: Receipt) -> WorkflowId:
        """A unique request key serializes duplicate confirmations, including concurrent retries."""
        row = Workflow(
            workspace_id=caller.workspace_id,
            name=new.name,
            description=new.description,
            draft=dict(new.draft),
            created_by=new.created_by,
            import_request=receipt.request_id,
            import_digest=receipt.digest,
        )
        try:
            with self._sessions.begin() as session:
                session.add(row)
                session.flush()
                return WorkflowId(row.id)
        except IntegrityError as error:
            with self._sessions() as session:
                old = session.scalar(
                    select(Workflow).where(
                        Workflow.workspace_id == caller.workspace_id, Workflow.import_request == receipt.request_id
                    )
                )
                if old is None:
                    raise WorkflowNameTakenError from error
                if old.import_digest != receipt.digest:
                    raise PackageError("import_preview_stale") from error
                return WorkflowId(old.id)

    def all(self, workspace_id: WorkspaceId) -> list[WorkflowSummary]:
        with self._sessions() as session:
            newest = (
                select(WorkflowRun.id)
                .where(
                    WorkflowRun.workspace_id == workspace_id,
                    WorkflowRun.workflow_id == Workflow.id,
                    WorkflowRun.trigger != RunTrigger.TEST,
                    WorkflowRun.status != WorkflowRunStatus.SKIPPED,
                )
                .order_by(WorkflowRun.created_at.desc())
                .limit(1)
                .correlate(Workflow)
                .scalar_subquery()
            )
            rows = session.execute(
                select(Workflow, WorkflowVersion.graph, WorkflowRun.id, WorkflowRun.status, WorkflowRun.created_at)
                .outerjoin(
                    WorkflowVersion,
                    and_(
                        WorkflowVersion.workflow_id == Workflow.id,
                        WorkflowVersion.version == Workflow.published_version,
                    ),
                )
                .outerjoin(WorkflowRun, WorkflowRun.id == newest)
                .where(Workflow.workspace_id == workspace_id)
                .order_by(Workflow.name)
            ).all()
            return [
                replace(
                    _summary(row),
                    triggers=triggers_of(graph or row.draft),
                    last_run=LastRun(run_id, status, created_at) if run_id else None,
                )
                for row, graph, run_id, status, created_at in rows
            ]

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

    def save_draft(
        self,
        workspace_id: WorkspaceId,
        workflow_id: WorkflowId,
        draft: Mapping[str, Any],
        expected: datetime | None = None,
    ) -> datetime:
        saved_at = utcnow()
        with self._sessions.begin() as session:
            statement = (
                update(Workflow)
                .where(Workflow.workspace_id == workspace_id, Workflow.id == workflow_id)
                .values(draft=dict(draft), draft_updated_at=saved_at, updated_at=saved_at)
            )
            if expected is not None:
                statement = statement.where(Workflow.draft_updated_at == expected)
            if _changed(session, statement) == 0:
                if expected is not None:
                    raise DraftConflictError
                raise WorkflowNotFoundError
        return saved_at

    def publish(
        self,
        workspace_id: WorkspaceId,
        workflow_id: WorkflowId,
        graph: Mapping[str, Any],
        by: AccountId,
        *,
        error_source: WorkflowId | None = None,
    ) -> VersionSummary:
        for attempt in range(PUBLISH_ATTEMPTS):
            try:
                return self._publish(workspace_id, workflow_id, graph, by, error_source=error_source)
            except IntegrityError:
                if attempt == PUBLISH_ATTEMPTS - 1:
                    raise
        raise AssertionError  # pragma: no cover - the loop returns or raises

    def _publish(
        self,
        workspace_id: WorkspaceId,
        workflow_id: WorkflowId,
        graph: Mapping[str, Any],
        by: AccountId,
        *,
        error_source: WorkflowId | None = None,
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
            row.error_workflow_id = error_source
            row.listens = RunTrigger.SSE in triggers_of(graph)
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

    def uses(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> tuple[WorkflowUse, ...]:
        with self._sessions() as session:
            mine = select(Workflow.id).where(Workflow.workspace_id == workspace_id, Workflow.id == workflow_id)
            if session.scalar(mine) is None:
                raise WorkflowNotFoundError
            return _uses(session, workspace_id, workflow_id, _tool(session, workspace_id, workflow_id))

    def delete(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> None:
        with self._sessions.begin() as session:
            tool = _tool(session, workspace_id, workflow_id)
            if used_by := _uses(session, workspace_id, workflow_id, tool):
                raise WorkflowInUseError(used_by)
            if tool is not None:
                # Hidden agents of workflows may keep a tool their node no longer names.
                detach_source(session, workspace_id, ToolSource.WORKFLOW, tool.id)
            statement = delete(Workflow).where(Workflow.workspace_id == workspace_id, Workflow.id == workflow_id)
            if _changed(session, statement) == 0:
                raise WorkflowNotFoundError

    def set_next_run(self, workspace_id: WorkspaceId, workflow_id: WorkflowId, at: datetime | None) -> None:
        with self._sessions.begin() as session:
            session.execute(
                update(Workflow)
                .where(Workflow.workspace_id == workspace_id, Workflow.id == workflow_id)
                .values(next_run_at=at)
            )

    def token(self, workspace_id: WorkspaceId, workflow_id: WorkflowId, use: TokenUse, rotate: bool) -> str:
        with self._sessions.begin() as session:
            row = session.scalar(
                select(Workflow)
                .where(Workflow.workspace_id == workspace_id, Workflow.id == workflow_id)
                .with_for_update()
            )
            if row is None:
                raise WorkflowNotFoundError
            token = row.webhook_token if use == "webhook" else row.form_token
            if rotate or token is None:
                token = secrets.token_urlsafe(TOKEN_BYTES)
                if use == "webhook":
                    row.webhook_token = token
                else:
                    row.form_token = token
            return token

    def by_token(self, use: TokenUse, token: str) -> TriggerTarget | None:
        column = Workflow.webhook_token if use == "webhook" else Workflow.form_token
        with self._sessions() as session:
            row = session.scalar(select(Workflow).where(column == token, workspace_open(Workflow.workspace_id)))
            return None if row is None else _target(row)

    def error_handlers(self, workspace_id: WorkspaceId, source: WorkflowId) -> list[TriggerTarget]:
        with self._sessions() as session:
            rows = session.scalars(
                select(Workflow).where(
                    Workflow.workspace_id == workspace_id,
                    Workflow.enabled.is_(True),
                    Workflow.error_workflow_id == source,
                )
            )
            return [_target(row) for row in rows]

    def listening(self) -> list[tuple[TriggerTarget, Mapping[str, Any]]]:
        published = (WorkflowVersion.workflow_id == Workflow.id) & (
            WorkflowVersion.version == Workflow.published_version
        )
        with self._sessions() as session:
            rows = session.execute(
                select(Workflow, WorkflowVersion.graph)
                .join(WorkflowVersion, published)
                .where(Workflow.enabled.is_(True), Workflow.listens.is_(True), workspace_open(Workflow.workspace_id))
            )
            return [(_target(row), graph) for row, graph in rows]

    def due(self, now: datetime, limit: int) -> list[TriggerTarget]:
        with self._sessions() as session:
            rows = session.scalars(
                select(Workflow)
                .where(Workflow.enabled.is_(True), Workflow.next_run_at <= now, workspace_open(Workflow.workspace_id))
                .order_by(Workflow.next_run_at)
                .limit(limit)
            ).all()
            return [_target(row) for row in rows]

    def move_next_run(self, workflow_id: WorkflowId, expected: datetime, at: datetime | None) -> bool:
        statement = (
            update(Workflow).where(Workflow.id == workflow_id, Workflow.next_run_at == expected).values(next_run_at=at)
        )
        with self._sessions.begin() as session:
            return _changed(session, statement) == 1


def _target(row: Workflow) -> TriggerTarget:
    return TriggerTarget(
        workspace_id=WorkspaceId(row.workspace_id),
        workflow_id=WorkflowId(row.id),
        enabled=row.enabled,
        published_version=row.published_version,
        next_run_at=row.next_run_at,
        name=row.name,
    )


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
        next_run_at=row.next_run_at,
    )


def _record(row: Workflow) -> WorkflowRecord:
    return WorkflowRecord(summary=_summary(row), draft=dict(row.draft), draft_updated_at=row.draft_updated_at)


def _version_summary(row: WorkflowVersion) -> VersionSummary:
    return VersionSummary(
        version=row.version,
        published_by=AccountId(row.published_by) if row.published_by else None,
        published_at=row.created_at,
    )


def _tool(session: Session, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> WorkflowTool | None:
    """The tool through which agents call the workflow."""
    return session.scalar(
        select(WorkflowTool).where(WorkflowTool.workspace_id == workspace_id, WorkflowTool.workflow_id == workflow_id)
    )


def _uses(
    session: Session, workspace_id: WorkspaceId, workflow_id: WorkflowId, tool: WorkflowTool | None
) -> tuple[WorkflowUse, ...]:
    """Agents with the tool, then workflows whose draft or live version calls the workflow or names the tool.

    An agent defined in a workflow step is found through that workflow, so its hidden app is not listed."""
    agents = (
        select(App.id, App.name)
        .join(AppToolAttachment, AppToolAttachment.app_id == App.id)
        .where(
            App.workspace_id == workspace_id,
            App.managed.is_(None),
            AppToolAttachment.source == ToolSource.WORKFLOW,
            AppToolAttachment.source_id == (str(tool.id) if tool else ""),
        )
        .order_by(App.name)
    )
    keys = (  # the agent whose API deployment lists the workflow
        select(App.id, App.name)
        .join(Deployment, Deployment.app_id == App.id)
        .join(DeploymentWorkflow, DeploymentWorkflow.deployment_id == Deployment.id)
        .where(App.workspace_id == workspace_id, DeploymentWorkflow.workflow_tool_id == (tool.id if tool else None))
    )
    found = {key: title for query in (agents, keys) for key, title in session.execute(query)}
    others = (
        select(Workflow.id, Workflow.name, Workflow.draft, WorkflowVersion.graph)
        .outerjoin(
            WorkflowVersion,
            and_(WorkflowVersion.workflow_id == Workflow.id, WorkflowVersion.version == Workflow.published_version),
        )
        .where(Workflow.workspace_id == workspace_id, Workflow.id != workflow_id)
        .order_by(Workflow.name)
    )
    name = tool.name if tool else None
    return (
        *(WorkflowUse(AppUseKind.AGENT, key, title) for key, title in found.items()),
        *(
            WorkflowUse(AppUseKind.WORKFLOW, key, title)
            for key, title, *graphs in session.execute(others)
            if any(_calls((graph or {}).get("nodes", []), str(workflow_id), name) for graph in graphs)
        ),
    )


def _calls(value: Any, workflow_id: str, tool: str | None) -> bool:
    """Whether settings, also those of a step inside another, run the workflow or give an agent its tool."""
    if isinstance(value, list):
        return any(_calls(item, workflow_id, tool) for item in value)
    if not isinstance(value, Mapping):
        return False
    if str(value.get("workflow_id")).lower() == workflow_id:
        return True
    tools = value.get("tools")
    if tool and isinstance(tools, list) and any(isinstance(t, Mapping) and t.get("name") == tool for t in tools):
        return True
    return any(_calls(item, workflow_id, tool) for item in value.values())
