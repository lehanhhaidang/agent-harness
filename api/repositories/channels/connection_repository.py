"""SQL implementation of `ConnectionStore`. Every statement filters by `workspace_id`, except the check that an
account is connected nowhere else in the installation (see `ChannelConnection`)."""

from datetime import datetime
from itertools import starmap
from typing import Any, Literal, cast
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.channels import ChannelConnectionState, ChannelReceiveMode
from enums.deployments import DeploymentKind
from enums.workflows import NodeType
from libs.caller import AppId, DeploymentId, EndUserId, WorkspaceId
from libs.clock import utcnow
from models import (
    ChannelConnection,
    ChannelSeenChat,
    Conversation,
    Deployment,
    EndUser,
    Message,
    Workflow,
    WorkflowVersion,
)
from repositories.workspace_access import workspace_open
from services.channels.contracts import (
    ChannelAccount,
    ChatInfo,
    ConnectionChange,
    ConnectionExistsError,
    ConnectionId,
    ConnectionLimitReachedError,
    ConnectionNameTakenError,
    ConnectionNotFoundError,
    ConnectionRecord,
    ConnectionUsage,
    NewConnection,
)
from services.channels.settings import (
    ChannelDeploymentTarget,
    PostedMessage,
    channel_settings_from_dict,
)

ACCOUNT_CONSTRAINT = "uq_channel_connections_channel_account_id"


def _record(row: ChannelConnection) -> ConnectionRecord:
    return ConnectionRecord(
        id=ConnectionId(row.id),
        channel=row.channel,
        name=row.name,
        account=ChannelAccount(id=row.account_id, name=row.account_name, username=row.account_username),
        status=row.status,
        last_error=row.last_error,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _unique_violation(error: IntegrityError) -> Exception:
    if ACCOUNT_CONSTRAINT in str(error.orig):
        return ConnectionExistsError()
    return ConnectionNameTakenError()


class SqlConnectionStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def list(self, workspace_id: WorkspaceId) -> list[ConnectionRecord]:
        statement = (
            select(ChannelConnection)
            .where(ChannelConnection.workspace_id == workspace_id)
            .order_by(ChannelConnection.created_at, ChannelConnection.id)
        )
        with self._sessions() as session:
            return [_record(row) for row in session.scalars(statement)]

    def get(self, workspace_id: WorkspaceId, connection_id: ConnectionId) -> ConnectionRecord:
        with self._sessions() as session:
            return _record(self._load(session, workspace_id, connection_id))

    def encrypted_credentials(self, workspace_id: WorkspaceId, connection_id: ConnectionId) -> str:
        with self._sessions() as session:
            return self._load(session, workspace_id, connection_id).encrypted_credentials

    def create(
        self, workspace_id: WorkspaceId, connection: NewConnection, *, max_per_workspace: int
    ) -> ConnectionRecord:
        """Concurrency: two saves of the same bot race on the unique (`channel`, `account_id`) constraint; the
        loser gets `ConnectionExistsError`. The limit is counted in the same transaction (a race may pass it by one)."""
        try:
            with self._sessions.begin() as session:
                count = session.scalar(
                    select(func.count())
                    .select_from(ChannelConnection)
                    .where(ChannelConnection.workspace_id == workspace_id)
                )
                if (count or 0) >= max_per_workspace:
                    raise ConnectionLimitReachedError
                row = ChannelConnection(
                    workspace_id=workspace_id,
                    channel=connection.channel,
                    name=connection.name,
                    account_id=connection.account.id,
                    account_name=connection.account.name,
                    encrypted_credentials=connection.encrypted_credentials,
                    account_username=connection.account.username,
                )
                row.id = connection.id
                session.add(row)
                session.flush()
                return _record(row)
        except IntegrityError as error:
            raise _unique_violation(error) from error

    def update(
        self, workspace_id: WorkspaceId, connection_id: ConnectionId, change: ConnectionChange
    ) -> ConnectionRecord:
        try:
            with self._sessions.begin() as session:
                row = self._load(session, workspace_id, connection_id)
                if change.name is not None:
                    row.name = change.name
                if change.account is not None:
                    row.account_id = change.account.id
                    row.account_name = change.account.name
                    row.account_username = change.account.username
                if change.encrypted_credentials is not None:
                    row.encrypted_credentials = change.encrypted_credentials
                if change.status is not None:
                    row.status = change.status
                    row.last_error = change.last_error
                row.updated_at = utcnow()
                session.flush()
                return _record(row)
        except IntegrityError as error:
            raise _unique_violation(error) from error

    def delete(self, workspace_id: WorkspaceId, connection_id: ConnectionId) -> None:
        with self._sessions.begin() as session:
            session.execute(
                delete(ChannelConnection).where(
                    ChannelConnection.workspace_id == workspace_id, ChannelConnection.id == connection_id
                )
            )

    @staticmethod
    def _load(session: Session, workspace_id: WorkspaceId, connection_id: ConnectionId) -> ChannelConnection:
        row = session.scalar(
            select(ChannelConnection).where(
                ChannelConnection.workspace_id == workspace_id, ChannelConnection.id == connection_id
            )
        )
        if row is None:
            raise ConnectionNotFoundError
        return row


class SqlConnectionUsages:
    """Workflows sending through a connection and deployments receiving through it (specs P4-08, P4-12)."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def of(self, workspace_id: WorkspaceId) -> dict[ConnectionId, tuple[ConnectionUsage, ...]]:
        workflows = select(Workflow.id, Workflow.name, Workflow.draft, Workflow.published_version).where(
            Workflow.workspace_id == workspace_id
        )
        published = select(WorkflowVersion.workflow_id, WorkflowVersion.version, WorkflowVersion.graph).where(
            WorkflowVersion.workspace_id == workspace_id
        )
        deployments = select(Deployment.id, Deployment.name, Deployment.connection_id).where(
            Deployment.workspace_id == workspace_id,
            Deployment.connection_id.is_not(None),
        )
        used: dict[ConnectionId, list[ConnectionUsage]] = {}
        with self._sessions() as session:
            for dep_id, dep_name, conn_id in session.execute(deployments):
                if conn_id is not None:
                    used.setdefault(ConnectionId(conn_id), []).append(ConnectionUsage("deployment", dep_id, dep_name))
            graphs = {(row.workflow_id, row.version): row.graph for row in session.execute(published)}
            for row in session.execute(workflows):
                live = graphs.get((row.id, row.published_version), {})
                for connection_id in _send_connections(row.draft) | _send_connections(live):
                    used.setdefault(connection_id, []).append(ConnectionUsage("workflow", row.id, row.name))
        return {key: tuple(value) for key, value in used.items()}


class SqlChannelSeenChatStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def record(self, workspace_id: WorkspaceId, connection_id: ConnectionId, chat: ChatInfo, now: datetime) -> None:
        try:
            with self._sessions.begin() as session:
                existing = session.scalar(
                    select(ChannelSeenChat).where(
                        ChannelSeenChat.workspace_id == workspace_id,
                        ChannelSeenChat.connection_id == connection_id,
                        ChannelSeenChat.chat_id == chat.id,
                    )
                )
                if existing is not None:
                    existing.title = chat.title
                    existing.kind = chat.kind
                    existing.username = chat.username
                    existing.last_seen_at = now
                    return
                session.add(
                    ChannelSeenChat(
                        workspace_id=workspace_id,
                        connection_id=connection_id,
                        chat_id=chat.id,
                        kind=chat.kind,
                        title=chat.title,
                        username=chat.username,
                        last_seen_at=now,
                    )
                )
        except IntegrityError:
            with self._sessions.begin() as session:
                session.execute(
                    update(ChannelSeenChat)
                    .where(
                        ChannelSeenChat.workspace_id == workspace_id,
                        ChannelSeenChat.connection_id == connection_id,
                        ChannelSeenChat.chat_id == chat.id,
                    )
                    .values(title=chat.title, kind=chat.kind, username=chat.username, last_seen_at=now)
                )

    def list(self, workspace_id: WorkspaceId, connection_id: ConnectionId, *, limit: int = 50) -> list[ChatInfo]:
        stmt = (
            select(ChannelSeenChat)
            .where(ChannelSeenChat.workspace_id == workspace_id, ChannelSeenChat.connection_id == connection_id)
            .order_by(ChannelSeenChat.last_seen_at.desc())
            .limit(limit)
        )
        with self._sessions() as session:
            return [
                ChatInfo(
                    id=row.chat_id,
                    title=row.title,
                    kind=cast(Literal["private", "group", "channel"], row.kind),
                    username=row.username,
                )
                for row in session.scalars(stmt)
            ]


class SqlChannelDeploymentStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def get_target(self, deployment_id: DeploymentId) -> ChannelDeploymentTarget | None:
        stmt = (
            select(Deployment, ChannelConnection.channel)
            .join(ChannelConnection, ChannelConnection.id == Deployment.connection_id)
            .where(
                Deployment.id == deployment_id,
                Deployment.kind == DeploymentKind.CHANNEL,
                workspace_open(Deployment.workspace_id),
            )
        )
        with self._sessions() as session:
            row = session.execute(stmt).first()
            return _target(row[0], row[1]) if row is not None else None

    def find_by_connection(
        self, workspace_id: WorkspaceId, connection_id: ConnectionId
    ) -> ChannelDeploymentTarget | None:
        stmt = (
            select(Deployment, ChannelConnection.channel)
            .join(ChannelConnection, ChannelConnection.id == Deployment.connection_id)
            .where(
                Deployment.workspace_id == workspace_id,
                Deployment.connection_id == connection_id,
                Deployment.kind == DeploymentKind.CHANNEL,
            )
        )
        with self._sessions() as session:
            row = session.execute(stmt).first()
            return _target(row[0], row[1]) if row is not None else None

    def posted(self, message_id: UUID) -> PostedMessage | None:
        statement = (
            select(Message.deployment_id, Conversation.scope, EndUser.subject, Message.answer)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .join(EndUser, EndUser.id == Message.end_user_id)
            .where(Message.id == message_id)
        )
        with self._sessions() as session:
            row = session.execute(statement).first()
        if row is None or row[1] is None:
            return None
        return PostedMessage(DeploymentId(row[0]), row[1], row[2], row[3])

    def list_active_runner_targets(self) -> list[ChannelDeploymentTarget]:
        stmt = (
            select(Deployment, ChannelConnection.channel)
            .join(ChannelConnection, ChannelConnection.id == Deployment.connection_id)
            .where(
                Deployment.kind == DeploymentKind.CHANNEL,
                Deployment.enabled.is_(True),
                workspace_open(Deployment.workspace_id),
            )
        )
        runner_modes = {ChannelReceiveMode.POLLING, ChannelReceiveMode.GATEWAY}
        with self._sessions() as session:
            targets = list(starmap(_target, session.execute(stmt).all()))
            return [t for t in targets if t.settings.receive_mode in runner_modes]

    def set_connection_state(
        self,
        workspace_id: WorkspaceId,
        deployment_id: DeploymentId,
        state: ChannelConnectionState,
        error: str | None = None,
    ) -> None:
        with self._sessions.begin() as session:
            dep = session.scalar(
                select(Deployment)
                .where(Deployment.workspace_id == workspace_id, Deployment.id == deployment_id)
                .with_for_update()
            )
            if dep is None:
                return
            updated = dict(dep.channel_settings or {})
            updated["connection_state"] = state.value
            updated["connection_error"] = error
            dep.channel_settings = updated
            dep.updated_at = utcnow()

    def upsert_channel_end_user(
        self, workspace_id: WorkspaceId, app_id: AppId, deployment_id: DeploymentId, subject: str
    ) -> EndUserId:
        now = utcnow()
        with self._sessions.begin() as session:
            existing = session.scalar(
                select(EndUser).where(
                    EndUser.workspace_id == workspace_id,
                    EndUser.deployment_id == deployment_id,
                    EndUser.subject == subject,
                )
            )
            if existing is not None:
                existing.last_seen_at = now
                return EndUserId(existing.id)
        try:
            with self._sessions.begin() as session:
                row = EndUser(
                    workspace_id=workspace_id,
                    app_id=app_id,
                    deployment_id=deployment_id,
                    subject=subject,
                    is_anonymous=False,
                    last_seen_at=now,
                )
                session.add(row)
                session.flush()
                return EndUserId(row.id)
        except IntegrityError:
            with self._sessions.begin() as session:
                winner = session.scalar(
                    select(EndUser).where(
                        EndUser.workspace_id == workspace_id,
                        EndUser.deployment_id == deployment_id,
                        EndUser.subject == subject,
                    )
                )
                assert winner is not None
                winner.last_seen_at = now
                return EndUserId(winner.id)


def _target(dep: Deployment, channel: str) -> ChannelDeploymentTarget:
    assert dep.connection_id is not None
    default_mode = ChannelReceiveMode.GATEWAY if channel == "discord" else ChannelReceiveMode.POLLING
    return ChannelDeploymentTarget(
        workspace_id=WorkspaceId(dep.workspace_id),
        app_id=AppId(dep.app_id),
        deployment_id=DeploymentId(dep.id),
        connection_id=ConnectionId(dep.connection_id),
        channel=channel,
        name=dep.name,
        enabled=dep.enabled,
        history_enabled=dep.history_enabled,
        settings=channel_settings_from_dict(dep.channel_settings, default_mode=default_mode),
    )


def _send_connections(graph: Any) -> set[ConnectionId]:
    found: set[ConnectionId] = set()
    nodes = graph.get("nodes", []) if isinstance(graph, dict) else []
    for node in nodes:
        if not isinstance(node, dict) or node.get("type") != NodeType.SEND:
            continue
        try:
            found.add(ConnectionId(UUID(str((node.get("settings") or {}).get("connection_id")))))
        except ValueError:
            continue
    return found
