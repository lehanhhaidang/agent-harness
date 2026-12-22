"""Context windows entered by admins."""

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import WorkspaceId
from models.providers import ModelContextWindow


class SqlContextWindowStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def get(self, workspace_id: WorkspaceId, provider: str, model: str) -> int | None:
        statement = select(ModelContextWindow.tokens).where(
            ModelContextWindow.workspace_id == workspace_id,
            ModelContextWindow.provider == provider,
            ModelContextWindow.model == model,
        )
        with self._sessions() as session:
            return session.scalar(statement)

    def save(self, workspace_id: WorkspaceId, provider: str, model: str, tokens: int | None) -> None:
        """Two first saves at once: the loser tries again, so the last write wins."""
        try:
            self._replace(workspace_id, provider, model, tokens)
        except IntegrityError:
            self._replace(workspace_id, provider, model, tokens)

    def _replace(self, workspace_id: WorkspaceId, provider: str, model: str, tokens: int | None) -> None:
        with self._sessions.begin() as session:
            session.execute(
                delete(ModelContextWindow).where(
                    ModelContextWindow.workspace_id == workspace_id,
                    ModelContextWindow.provider == provider,
                    ModelContextWindow.model == model,
                )
            )
            if tokens is not None:
                session.add(
                    ModelContextWindow(workspace_id=workspace_id, provider=provider, model=model, tokens=tokens)
                )
