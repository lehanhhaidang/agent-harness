"""SQL implementation of `AppDeletionStore`. Every statement filters by `workspace_id`."""

from collections.abc import Collection, Iterator, Mapping
from typing import Any
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from enums.apps import AppUseKind
from enums.audit import AuditAction, AuditActor
from enums.chat import TERMINAL_STATUSES, MessageStatus
from enums.evaluation import EvaluationStatus
from enums.tools import ToolSource
from enums.workflows import NodeType
from libs.caller import AccountId, AppId, WorkspaceId
from models import (
    App,
    AppTool,
    AppToolAttachment,
    Conversation,
    Document,
    EvaluationRun,
    Message,
    MessageAttachment,
    Workflow,
    WorkflowVersion,
)
from repositories.audit.audit_repository import audit_row
from repositories.files.file_rows import delete_file_rows
from repositories.tool_policy.attachment_repository import detach_source
from services.apps.contracts import AppNotFoundError
from services.apps.deletion import AppInUseError, AppUse, RemovedApp, UnfinishedRun
from services.audit.contracts import NewAuditEvent
from services.chat.contracts import ConversationId, RunId
from services.workflows.agents import MANAGED_WORKFLOW_AGENT

UNFINISHED_EVALUATIONS = (EvaluationStatus.PENDING, EvaluationStatus.RUNNING)


class SqlAppDeletionStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def inspect(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[tuple[AppUse, ...], int]:
        count = select(func.count()).where(Conversation.workspace_id == workspace_id, Conversation.app_id == app_id)
        with self._sessions() as session:
            _deletable(session, workspace_id, app_id)
            return _uses(session, workspace_id, app_id, _tools(session, workspace_id, app_id)), session.scalar(
                count
            ) or 0

    def delete(self, workspace_id: WorkspaceId, app_id: AppId, by: AccountId) -> RemovedApp:
        with self._sessions.begin() as session:
            # The lock keeps new conversations, attachments, and channels from appearing below.
            app = _deletable(session, workspace_id, app_id, lock=True)
            tools = _tools(session, workspace_id, app_id)
            if used_by := _uses(session, workspace_id, app_id, tools):
                raise AppInUseError(used_by)
            runs = _unfinished(session, workspace_id, app_id)
            attached = select(MessageAttachment.file_id).where(
                MessageAttachment.workspace_id == workspace_id, MessageAttachment.app_id == app_id
            )
            file_ids = set(session.scalars(attached))
            for tool_id in tools:
                # Hidden agents of workflows may keep a tool their node no longer names.
                detach_source(session, workspace_id, ToolSource.APP, tool_id)
            event = NewAuditEvent(
                workspace_id=workspace_id,
                actor=AuditActor.ACCOUNT,
                actor_id=str(by),
                action=AuditAction.AGENT_DELETED,
                app_id=app_id,
                details={"name": app.name},
            )
            session.add(audit_row(event))
            session.execute(delete(App).where(App.workspace_id == workspace_id, App.id == app_id))
            unused = file_ids - _referenced(session, file_ids)
            return RemovedApp(runs, delete_file_rows(session, workspace_id, list(unused)))


def _deletable(session: Session, workspace_id: WorkspaceId, app_id: AppId, *, lock: bool = False) -> App:
    """Agents the harness made (`App.managed`) count as missing, as on every console route (spec P4-03, item 7)."""
    statement = select(App).where(App.workspace_id == workspace_id, App.id == app_id, App.managed.is_(None))
    app = session.scalar(statement.with_for_update() if lock else statement)
    if app is None:
        raise AppNotFoundError
    return app


def _tools(session: Session, workspace_id: WorkspaceId, app_id: AppId) -> dict[UUID, str]:
    """The tools through which others call the app: id to technical name."""
    mine = select(AppTool.id, AppTool.name).where(AppTool.workspace_id == workspace_id, AppTool.app_id == app_id)
    return dict(session.execute(mine).tuples().all())


def _uses(session: Session, workspace_id: WorkspaceId, app_id: AppId, tools: Mapping[UUID, str]) -> tuple[AppUse, ...]:
    callers = (
        select(App.id, App.name)
        .join(AppToolAttachment, AppToolAttachment.app_id == App.id)
        .where(
            App.workspace_id == workspace_id,
            App.id != app_id,
            or_(App.managed.is_(None), App.managed != MANAGED_WORKFLOW_AGENT),
            AppToolAttachment.source == ToolSource.APP,
            AppToolAttachment.source_id.in_([str(tool_id) for tool_id in tools]),
        )
        .distinct()
        .order_by(App.name)
    )
    evaluations = (
        select(EvaluationRun.id, EvaluationRun.dataset_name)
        .where(
            EvaluationRun.workspace_id == workspace_id,
            EvaluationRun.app_id == app_id,
            EvaluationRun.status.in_(UNFINISHED_EVALUATIONS),
        )
        .order_by(EvaluationRun.created_at)
    )
    return (
        *_workflows(session, workspace_id, app_id, frozenset(tools.values())),
        *(AppUse(AppUseKind.AGENT, key, name) for key, name in session.execute(callers)),
        *(AppUse(AppUseKind.EVALUATION, key, name) for key, name in session.execute(evaluations)),
    )


def _workflows(
    session: Session, workspace_id: WorkspaceId, app_id: AppId, tool_names: Collection[str]
) -> Iterator[AppUse]:
    """Workflows whose draft or live version uses the app, turned off ones included."""
    statement = (
        select(Workflow.id, Workflow.name, Workflow.draft, WorkflowVersion.graph)
        .outerjoin(
            WorkflowVersion,
            and_(
                WorkflowVersion.workspace_id == Workflow.workspace_id,
                WorkflowVersion.workflow_id == Workflow.id,
                WorkflowVersion.version == Workflow.published_version,
            ),
        )
        .where(Workflow.workspace_id == workspace_id)
        .order_by(Workflow.name)
    )
    for key, name, draft, live in session.execute(statement):
        nodes = [*(draft or {}).get("nodes", []), *(live or {}).get("nodes", [])]
        if any(_node_uses(node, app_id, tool_names) for node in nodes):
            yield AppUse(AppUseKind.WORKFLOW, key, name)


def _node_uses(node: Mapping[str, Any], app_id: AppId, tool_names: Collection[str]) -> bool:
    settings = node.get("settings") or {}
    if node.get("type") == NodeType.TOOL:
        return settings.get("tool") in tool_names
    if node.get("type") != NodeType.AGENT:
        return False
    if settings.get("mode") == "use":
        return str(settings.get("agent_id")).lower() == str(app_id)
    tools = settings.get("tools")
    return isinstance(tools, list) and any(isinstance(t, Mapping) and t.get("name") in tool_names for t in tools)


def _unfinished(session: Session, workspace_id: WorkspaceId, app_id: AppId) -> tuple[UnfinishedRun, ...]:
    statement = select(Message.id, Message.conversation_id, Message.status).where(
        Message.workspace_id == workspace_id, Message.app_id == app_id, Message.status.not_in(TERMINAL_STATUSES)
    )
    return tuple(
        UnfinishedRun(RunId(key), ConversationId(conversation), status is MessageStatus.WAITING)
        for key, conversation, status in session.execute(statement)
    )


def _referenced(session: Session, file_ids: Collection[UUID]) -> set[UUID]:
    """Those of `file_ids` a document or another app's message still uses."""
    documents = select(Document.file_id).where(Document.file_id.in_(file_ids))
    messages = select(MessageAttachment.file_id).where(MessageAttachment.file_id.in_(file_ids))
    return {*session.scalars(documents), *session.scalars(messages)}
