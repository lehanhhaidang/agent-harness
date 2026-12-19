"""SQL implementation of `CustomProviderStore`. Every statement filters by `workspace_id`."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import CustomProvider
from services.providers.contracts import (
    CustomProviderId,
    CustomProviderNotFoundError,
    CustomProviderRecord,
    CustomProviderSlugTakenError,
)


class SqlCustomProviderStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def list(self, workspace_id: WorkspaceId) -> list[CustomProviderRecord]:
        statement = (
            select(CustomProvider)
            .where(CustomProvider.workspace_id == workspace_id)
            .order_by(CustomProvider.created_at, CustomProvider.id)
        )
        with self._sessions() as session:
            return [_record(row) for row in session.scalars(statement)]

    def get(self, workspace_id: WorkspaceId, provider_id: CustomProviderId) -> CustomProviderRecord:
        with self._sessions() as session:
            row = session.scalar(
                select(CustomProvider).where(
                    CustomProvider.workspace_id == workspace_id, CustomProvider.id == provider_id
                )
            )
            if row is None:
                raise CustomProviderNotFoundError
            return _record(row)

    def get_by_slug(self, workspace_id: WorkspaceId, slug: str) -> CustomProviderRecord | None:
        with self._sessions() as session:
            row = session.scalar(
                select(CustomProvider).where(CustomProvider.workspace_id == workspace_id, CustomProvider.slug == slug)
            )
            return None if row is None else _record(row)

    def create(  # noqa: PLR0913 - mirrors columns of a new custom provider row
        self,
        workspace_id: WorkspaceId,
        *,
        provider_id: CustomProviderId,
        slug: str,
        label: str,
        base_url: str,
        encrypted_api_key: str | None,
        models: tuple[str, ...],
    ) -> CustomProviderRecord:
        try:
            with self._sessions.begin() as session:
                row = CustomProvider(
                    workspace_id=workspace_id,
                    slug=slug,
                    label=label,
                    base_url=base_url,
                    encrypted_api_key=encrypted_api_key,
                    models=list(models),
                )
                row.id = provider_id
                session.add(row)
                session.flush()
                return _record(row)
        except IntegrityError as error:
            raise CustomProviderSlugTakenError from error

    def update(  # noqa: PLR0913 - mirrors editable columns of a custom provider row
        self,
        workspace_id: WorkspaceId,
        provider_id: CustomProviderId,
        *,
        label: str,
        base_url: str,
        encrypted_api_key: str | None,
        models: tuple[str, ...],
    ) -> CustomProviderRecord:
        with self._sessions.begin() as session:
            row = session.scalar(
                select(CustomProvider)
                .where(CustomProvider.workspace_id == workspace_id, CustomProvider.id == provider_id)
                .with_for_update()
            )
            if row is None:
                raise CustomProviderNotFoundError
            row.label = label
            row.base_url = base_url
            row.encrypted_api_key = encrypted_api_key
            row.models = list(models)
            row.updated_at = utcnow()
            session.flush()
            return _record(row)

    def delete(self, workspace_id: WorkspaceId, provider_id: CustomProviderId) -> None:
        with self._sessions.begin() as session:
            row = session.scalar(
                select(CustomProvider)
                .where(CustomProvider.workspace_id == workspace_id, CustomProvider.id == provider_id)
                .with_for_update()
            )
            if row is None:
                raise CustomProviderNotFoundError
            session.delete(row)


def _record(row: CustomProvider) -> CustomProviderRecord:
    return CustomProviderRecord(
        id=CustomProviderId(row.id),
        workspace_id=WorkspaceId(row.workspace_id),
        slug=row.slug,
        label=row.label,
        base_url=row.base_url,
        encrypted_api_key=row.encrypted_api_key,
        models=tuple(row.models or ()),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
