"""SQL implementation of `CredentialStore` for tool plugins. Every statement filters by `workspace_id`."""

from typing import Any, cast

from sqlalchemy import CursorResult, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import ToolCredential


class SqlToolCredentialStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def get(self, workspace_id: WorkspaceId, provider: str) -> str | None:
        statement = select(ToolCredential.encrypted_values).where(
            ToolCredential.workspace_id == workspace_id, ToolCredential.plugin == provider
        )
        with self._sessions() as session:
            return session.scalar(statement)

    def configured_providers(self, workspace_id: WorkspaceId) -> set[str]:
        statement = select(ToolCredential.plugin).where(ToolCredential.workspace_id == workspace_id)
        with self._sessions() as session:
            return set(session.scalars(statement))

    def save(self, workspace_id: WorkspaceId, provider: str, encrypted: str) -> None:
        """Update the row, or insert it when missing.

        Concurrency: the unique (workspace_id, plugin) constraint decides a race between two first
        saves; the loser retries as an update, so the last write wins.
        """
        try:
            self._update_or_insert(workspace_id, provider, encrypted)
        except IntegrityError:
            self._update_or_insert(workspace_id, provider, encrypted)

    def delete(self, workspace_id: WorkspaceId, provider: str) -> None:
        with self._sessions.begin() as session:
            session.execute(
                delete(ToolCredential).where(
                    ToolCredential.workspace_id == workspace_id, ToolCredential.plugin == provider
                )
            )

    def _update_or_insert(self, workspace_id: WorkspaceId, plugin: str, encrypted: str) -> None:
        with self._sessions.begin() as session:
            statement = (
                update(ToolCredential)
                .where(ToolCredential.workspace_id == workspace_id, ToolCredential.plugin == plugin)
                .values(encrypted_values=encrypted, updated_at=utcnow())
            )
            result = cast(CursorResult[Any], session.execute(statement))
            if result.rowcount == 0:
                session.add(ToolCredential(workspace_id=workspace_id, plugin=plugin, encrypted_values=encrypted))
