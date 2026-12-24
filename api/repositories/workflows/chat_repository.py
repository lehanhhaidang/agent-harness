"""Messages to a workflow's bots, and the hidden agent the bots belong to (spec W10-10)."""

from uuid import UUID

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session, aliased, sessionmaker

from enums.chat import TERMINAL_STATUSES, MessageStatus
from libs.caller import AppId, DeploymentId, WorkspaceId
from models import App, ChannelConnection, Conversation, Deployment, EndUser, Message, Workflow
from services.chat.contracts import RunId
from services.workflows.chats import MANAGED_WORKFLOW_CHAT, Place
from services.workflows.contracts import WorkflowId, WorkflowNotFoundError

CHAT_NODE = ":chat"
"""In `apps.workflow_node`; no step's key has a colon, so it never clashes."""


class SqlWorkflowChatStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def workflow_of(self, run_id: RunId) -> WorkflowId | None:
        statement = (
            select(App.workflow_id)
            .join(Message, Message.app_id == App.id)
            .where(Message.id == run_id, App.managed == MANAGED_WORKFLOW_CHAT)
        )
        with self._sessions() as session:
            found = session.scalar(statement)
            return None if found is None else WorkflowId(found)

    def ahead(self, run_id: RunId) -> int:
        this, earlier = aliased(Message), aliased(Message)
        statement = (
            select(func.count())
            .select_from(earlier)
            .join(this, this.conversation_id == earlier.conversation_id)
            .where(
                this.id == run_id,
                earlier.status.not_in(TERMINAL_STATUSES),
                tuple_(earlier.created_at, earlier.id) < tuple_(this.created_at, this.id),
            )
        )
        with self._sessions() as session:
            return session.scalar(statement) or 0

    def following(self, run_id: RunId) -> RunId | None:
        this, other = aliased(Message), aliased(Message)
        statement = (
            select(other.id, other.status)
            .join(this, this.conversation_id == other.conversation_id)
            .where(this.id == run_id, other.status.not_in(TERMINAL_STATUSES))
            .order_by(other.created_at, other.id)
            .limit(1)
        )
        with self._sessions() as session:
            found = session.execute(statement).first()
            return RunId(found[0]) if found and found[1] is MessageStatus.PENDING else None

    def append(self, run_id: RunId, text: str) -> str | None:
        with self._sessions.begin() as session:
            message = session.scalar(select(Message).where(Message.id == run_id).with_for_update())
            if message is None or message.status is not MessageStatus.RUNNING:
                return None
            added = f"\n\n{text}" if message.answer else text
            message.answer = (message.answer or "") + added
            return added

    def place(self, workspace_id: WorkspaceId, conversation_id: UUID) -> Place | None:
        statement = (
            select(
                Conversation.deployment_id,
                Deployment.kind,
                Deployment.enabled,
                ChannelConnection.channel,
                Conversation.scope,
                EndUser.subject,
            )
            .join(EndUser, EndUser.id == Conversation.end_user_id)
            .join(Deployment, Deployment.id == Conversation.deployment_id)
            .outerjoin(ChannelConnection, ChannelConnection.id == Deployment.connection_id)
            .where(Conversation.id == conversation_id, Conversation.workspace_id == workspace_id)
        )
        with self._sessions() as session:
            found = session.execute(statement).first()
            return Place(DeploymentId(found[0]), *found[1:]) if found else None

    def bots_agent(self, workspace_id: WorkspaceId, workflow_id: WorkflowId, *, create: bool = False) -> AppId | None:
        """The hidden agent of the workflow's bots; None when it has none and `create` is off."""
        with self._sessions.begin() as session:
            workflow = session.scalar(
                select(Workflow.id)
                .where(Workflow.workspace_id == workspace_id, Workflow.id == workflow_id)
                .with_for_update()
            )
            if workflow is None:
                raise WorkflowNotFoundError
            app = session.scalar(
                select(App).where(App.workflow_id == workflow_id, App.managed == MANAGED_WORKFLOW_CHAT)
            )
            if app is None and create:
                app = App(
                    workspace_id=workspace_id,
                    name=f"Workflow {workflow_id}",
                    managed=MANAGED_WORKFLOW_CHAT,
                    workflow_id=workflow_id,
                    workflow_node=CHAT_NODE,
                )
                session.add(app)
                session.flush()
            return AppId(app.id) if app else None
