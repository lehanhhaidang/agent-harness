"""SQL implementation of `PromptStore`. Every statement filters by `workspace_id`."""

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import AccountId, WorkspaceId
from libs.clock import utcnow
from models import AppRole, PromptVersion
from services.apps.contracts import (
    PromptConflictError,
    PromptVersionNotFoundError,
    PromptVersionRecord,
    RoleId,
    RoleNotFoundError,
)


def _version_record(row: PromptVersion) -> PromptVersionRecord:
    published_by = AccountId(row.published_by) if row.published_by else None
    return PromptVersionRecord(
        version=row.version, content=row.content, published_at=row.created_at, published_by=published_by
    )


class SqlPromptStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def get_draft(self, workspace_id: WorkspaceId, role_id: RoleId) -> str:
        statement = select(AppRole.draft_prompt).where(AppRole.workspace_id == workspace_id, AppRole.id == role_id)
        with self._sessions() as session:
            draft = session.scalar(statement)
        if draft is None:
            raise RoleNotFoundError
        return draft

    def save_draft(self, workspace_id: WorkspaceId, role_id: RoleId, content: str) -> None:
        statement = (
            update(AppRole)
            .where(AppRole.workspace_id == workspace_id, AppRole.id == role_id)
            .values(draft_prompt=content, updated_at=utcnow())
        )
        with self._sessions.begin() as session:
            session.execute(statement)

    def history(self, workspace_id: WorkspaceId, role_id: RoleId) -> list[PromptVersionRecord]:
        statement = (
            select(PromptVersion)
            .where(PromptVersion.workspace_id == workspace_id, PromptVersion.role_id == role_id)
            .order_by(PromptVersion.version.desc())
        )
        with self._sessions() as session:
            return [_version_record(row) for row in session.scalars(statement)]

    def get_version(self, workspace_id: WorkspaceId, role_id: RoleId, version: int) -> PromptVersionRecord:
        statement = select(PromptVersion).where(
            PromptVersion.workspace_id == workspace_id,
            PromptVersion.role_id == role_id,
            PromptVersion.version == version,
        )
        with self._sessions() as session:
            row = session.scalar(statement)
            if row is None:
                raise PromptVersionNotFoundError
            return _version_record(row)

    def publish(self, workspace_id: WorkspaceId, role_id: RoleId, content: str, by: AccountId | None) -> int:
        latest = select(func.coalesce(func.max(PromptVersion.version), 0)).where(
            PromptVersion.workspace_id == workspace_id, PromptVersion.role_id == role_id
        )
        try:
            with self._sessions.begin() as session:
                version = (session.scalar(latest) or 0) + 1
                session.add(
                    PromptVersion(
                        workspace_id=workspace_id, role_id=role_id, version=version, content=content, published_by=by
                    )
                )
                session.execute(
                    update(AppRole)
                    .where(AppRole.workspace_id == workspace_id, AppRole.id == role_id)
                    .values(published_version=version, updated_at=utcnow())
                )
        except IntegrityError as error:
            raise PromptConflictError from error
        return version
