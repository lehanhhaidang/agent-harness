"""SQL implementation of `ConnectionStore`. Every statement filters by `workspace_id`, except the check that an
account is connected nowhere else in the installation (see `ChannelConnection`)."""

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import ChannelConnection
from services.channels.contracts import (
    ChannelAccount,
    ConnectionChange,
    ConnectionExistsError,
    ConnectionId,
    ConnectionLimitReachedError,
    ConnectionNameTakenError,
    ConnectionNotFoundError,
    ConnectionRecord,
    NewConnection,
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


class NoConnectionUsages:
    """Nothing uses connections yet: the Send node (P4-08 part B) and Telegram deployments (part C) add usages."""

    def of(self, workspace_id: WorkspaceId) -> dict[ConnectionId, tuple]:  # noqa: ARG002 - nothing to look up yet
        return {}
