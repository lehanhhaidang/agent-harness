"""SQL implementation of `DefaultEmbeddingStore`: at most one row per workspace."""

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import WorkspaceDefaultEmbedding
from services.embeddings.contracts import EmbeddingModelChoice


class SqlDefaultEmbeddingStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def get(self, workspace_id: WorkspaceId) -> EmbeddingModelChoice | None:
        with self._sessions() as session:
            row = session.scalar(
                select(WorkspaceDefaultEmbedding).where(WorkspaceDefaultEmbedding.workspace_id == workspace_id)
            )
            return EmbeddingModelChoice(row.provider, row.model) if row is not None else None

    def save(self, workspace_id: WorkspaceId, choice: EmbeddingModelChoice) -> None:
        """Insert or replace. Two first saves race on the unique `workspace_id`; the loser retries as an update."""
        if self._update(workspace_id, choice):
            return
        try:
            with self._sessions.begin() as session:
                session.add(
                    WorkspaceDefaultEmbedding(workspace_id=workspace_id, provider=choice.provider, model=choice.model)
                )
        except IntegrityError:
            if not self._update(workspace_id, choice):
                raise

    def clear(self, workspace_id: WorkspaceId) -> None:
        with self._sessions.begin() as session:
            session.execute(
                delete(WorkspaceDefaultEmbedding).where(WorkspaceDefaultEmbedding.workspace_id == workspace_id)
            )

    def _update(self, workspace_id: WorkspaceId, choice: EmbeddingModelChoice) -> bool:
        with self._sessions.begin() as session:
            updated = session.scalar(
                update(WorkspaceDefaultEmbedding)
                .where(WorkspaceDefaultEmbedding.workspace_id == workspace_id)
                .values(provider=choice.provider, model=choice.model, updated_at=utcnow())
                .returning(WorkspaceDefaultEmbedding.id)
            )
            return updated is not None
