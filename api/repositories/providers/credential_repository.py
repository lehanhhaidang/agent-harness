"""SQL implementation of `CredentialStore`. Every statement filters by `workspace_id`."""

from typing import Any, cast

from sqlalchemy import CursorResult, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import ProviderCredential


class SqlCredentialStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def get(self, workspace_id: WorkspaceId, provider: str) -> str | None:
        statement = select(ProviderCredential.encrypted_values).where(
            ProviderCredential.workspace_id == workspace_id, ProviderCredential.provider == provider
        )
        with self._sessions() as session:
            return session.scalar(statement)

    def configured_providers(self, workspace_id: WorkspaceId) -> set[str]:
        statement = select(ProviderCredential.provider).where(ProviderCredential.workspace_id == workspace_id)
        with self._sessions() as session:
            return set(session.scalars(statement))

    def save(self, workspace_id: WorkspaceId, provider: str, encrypted: str) -> None:
        """Update the row, or insert it when missing.

        Concurrency: the unique (workspace_id, provider) constraint decides a race between
        two first saves; the loser retries as an update, so the last write wins.
        """
        try:
            self._update_or_insert(workspace_id, provider, encrypted)
        except IntegrityError:
            self._update_or_insert(workspace_id, provider, encrypted)

    def delete(self, workspace_id: WorkspaceId, provider: str) -> None:
        with self._sessions.begin() as session:
            session.execute(
                delete(ProviderCredential).where(
                    ProviderCredential.workspace_id == workspace_id, ProviderCredential.provider == provider
                )
            )

    def _update_or_insert(self, workspace_id: WorkspaceId, provider: str, encrypted: str) -> None:
        with self._sessions.begin() as session:
            statement = (
                update(ProviderCredential)
                .where(ProviderCredential.workspace_id == workspace_id, ProviderCredential.provider == provider)
                .values(encrypted_values=encrypted, updated_at=utcnow())
            )
            result = cast(CursorResult[Any], session.execute(statement))
            if result.rowcount == 0:
                session.add(
                    ProviderCredential(workspace_id=workspace_id, provider=provider, encrypted_values=encrypted)
                )
