"""SQL implementation of `UploadLimitsStore`: one row per workspace."""

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import WorkspaceId
from models import WorkspaceUploadLimits
from services.files.contracts import UploadLimits


class SqlUploadLimitsStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def get(self, workspace_id: WorkspaceId) -> UploadLimits | None:
        with self._sessions() as session:
            row = session.scalar(
                select(WorkspaceUploadLimits).where(WorkspaceUploadLimits.workspace_id == workspace_id)
            )
            if row is None:
                return None
            return UploadLimits(max_file_bytes=row.max_file_bytes, allowed_extensions=frozenset(row.allowed_extensions))

    def save(self, workspace_id: WorkspaceId, limits: UploadLimits) -> None:
        """Insert or replace. The row is locked while it is replaced, so concurrent saves apply one after another."""
        with self._sessions.begin() as session:
            row = session.scalar(
                select(WorkspaceUploadLimits)
                .where(WorkspaceUploadLimits.workspace_id == workspace_id)
                .with_for_update()
            )
            extensions = sorted(limits.allowed_extensions)
            if row is None:
                session.add(
                    WorkspaceUploadLimits(
                        workspace_id=workspace_id, max_file_bytes=limits.max_file_bytes, allowed_extensions=extensions
                    )
                )
                return
            row.max_file_bytes = limits.max_file_bytes
            row.allowed_extensions = extensions
