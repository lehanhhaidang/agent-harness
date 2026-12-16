"""SQL implementation of `PromptStore`. Every statement filters by `workspace_id`."""

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import AccountId, AppId, WorkspaceId
from libs.clock import utcnow
from models import App, PromptVersion
from services.apps.contracts import (
    AppNotFoundError,
    PromptConflictError,
    PromptVersionNotFoundError,
    PromptVersionRecord,
)


def _version_record(row: PromptVersion) -> PromptVersionRecord:
    published_by = AccountId(row.published_by) if row.published_by else None
    return PromptVersionRecord(
        version=row.version, content=row.content, published_at=row.created_at, published_by=published_by
    )


class SqlPromptStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def get_draft(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[str, int | None]:
        statement = select(App.draft_prompt, App.published_version).where(
            App.workspace_id == workspace_id, App.id == app_id
        )
        with self._sessions() as session:
            row = session.execute(statement).first()
        if row is None:
            raise AppNotFoundError
        return row.draft_prompt, row.published_version

    def save_draft(self, workspace_id: WorkspaceId, app_id: AppId, content: str) -> None:
        statement = (
            update(App)
            .where(App.workspace_id == workspace_id, App.id == app_id)
            .values(draft_prompt=content, updated_at=utcnow())
        )
        with self._sessions.begin() as session:
            session.execute(statement)

    def history(self, workspace_id: WorkspaceId, app_id: AppId) -> list[PromptVersionRecord]:
        statement = (
            select(PromptVersion)
            .where(PromptVersion.workspace_id == workspace_id, PromptVersion.app_id == app_id)
            .order_by(PromptVersion.version.desc())
        )
        with self._sessions() as session:
            return [_version_record(row) for row in session.scalars(statement)]

    def get_version(self, workspace_id: WorkspaceId, app_id: AppId, version: int) -> PromptVersionRecord:
        statement = select(PromptVersion).where(
            PromptVersion.workspace_id == workspace_id,
            PromptVersion.app_id == app_id,
            PromptVersion.version == version,
        )
        with self._sessions() as session:
            row = session.scalar(statement)
            if row is None:
                raise PromptVersionNotFoundError
            return _version_record(row)

    def publish(self, workspace_id: WorkspaceId, app_id: AppId, content: str, by: AccountId | None) -> int:
        latest = select(func.coalesce(func.max(PromptVersion.version), 0)).where(
            PromptVersion.workspace_id == workspace_id, PromptVersion.app_id == app_id
        )
        try:
            with self._sessions.begin() as session:
                version = (session.scalar(latest) or 0) + 1
                session.add(
                    PromptVersion(
                        workspace_id=workspace_id, app_id=app_id, version=version, content=content, published_by=by
                    )
                )
                session.execute(
                    update(App)
                    .where(App.workspace_id == workspace_id, App.id == app_id)
                    .values(published_version=version, updated_at=utcnow())
                )
        except IntegrityError as error:
            raise PromptConflictError from error
        return version
