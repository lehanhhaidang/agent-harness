"""SQL implementation of `ExternalApiStore`. Every query is scoped to the workspace."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import ScalarSelect, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import AccountId, RoleId, WorkspaceId
from models import AppRole, ExternalKnowledgeApi, KnowledgeBase
from services.external_knowledge.contracts import (
    ExternalApiId,
    ExternalApiInUseError,
    ExternalApiNameTakenError,
    ExternalApiNotFoundError,
    StoredExternalApi,
)


class SqlExternalApiStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def list_apis(self, workspace_id: WorkspaceId) -> list[tuple[ExternalApiId, StoredExternalApi, int, datetime]]:
        with self._sessions() as session:
            rows = session.execute(
                select(ExternalKnowledgeApi, _usage())
                .where(ExternalKnowledgeApi.workspace_id == workspace_id)
                .order_by(ExternalKnowledgeApi.name)
            ).all()
            return [(ExternalApiId(row.id), _stored(row), count, row.created_at) for row, count in rows]

    def get_api(self, workspace_id: WorkspaceId, api_id: ExternalApiId) -> tuple[StoredExternalApi, int, datetime]:
        with self._sessions() as session:
            found = session.execute(
                select(ExternalKnowledgeApi, _usage()).where(
                    ExternalKnowledgeApi.workspace_id == workspace_id, ExternalKnowledgeApi.id == api_id
                )
            ).first()
            if found is None:
                raise ExternalApiNotFoundError
            row, count = found
            return _stored(row), count, row.created_at

    def create_api(self, workspace_id: WorkspaceId, api: StoredExternalApi) -> ExternalApiId:
        try:
            with self._sessions.begin() as session:
                row = ExternalKnowledgeApi(
                    workspace_id=workspace_id,
                    name=api.name,
                    endpoint=api.endpoint,
                    encrypted_api_key=api.encrypted_api_key,
                    identity_mode=api.identity_mode,
                    timeout_seconds=api.timeout_seconds,
                    created_by=api.created_by,
                )
                session.add(row)
                session.flush()
                return ExternalApiId(row.id)
        except IntegrityError as error:
            raise ExternalApiNameTakenError from error

    def update_api(self, workspace_id: WorkspaceId, api_id: ExternalApiId, api: StoredExternalApi) -> None:
        try:
            with self._sessions.begin() as session:
                row = _load(session, workspace_id, api_id)
                row.name = api.name
                row.endpoint = api.endpoint
                row.encrypted_api_key = api.encrypted_api_key
                row.identity_mode = api.identity_mode
                row.timeout_seconds = api.timeout_seconds
        except IntegrityError as error:
            raise ExternalApiNameTakenError from error

    def delete_api(self, workspace_id: WorkspaceId, api_id: ExternalApiId) -> None:
        """The foreign key (`ON DELETE RESTRICT`) also refuses a knowledge base linked concurrently."""
        try:
            with self._sessions.begin() as session:
                row = _load(session, workspace_id, api_id)
                used = session.scalar(select(func.count()).where(KnowledgeBase.external_api_id == api_id))
                if used:
                    raise ExternalApiInUseError
                session.delete(row)
        except IntegrityError as error:
            raise ExternalApiInUseError from error

    def role_names(self, workspace_id: WorkspaceId, role_ids: Sequence[RoleId]) -> tuple[str, ...]:
        if not role_ids:
            return ()
        with self._sessions() as session:
            names = dict(
                session.execute(
                    select(AppRole.id, AppRole.name).where(
                        AppRole.workspace_id == workspace_id, AppRole.id.in_(role_ids)
                    )
                ).all()
            )
        return tuple(names[r] for r in role_ids if r in names)


def _usage() -> ScalarSelect[int]:
    """How many knowledge bases use the connection of the outer row."""
    return (
        select(func.count())
        .where(KnowledgeBase.external_api_id == ExternalKnowledgeApi.id)
        .correlate(ExternalKnowledgeApi)
        .scalar_subquery()
    )


def _load(session: Session, workspace_id: WorkspaceId, api_id: ExternalApiId) -> ExternalKnowledgeApi:
    row = session.scalar(
        select(ExternalKnowledgeApi)
        .where(ExternalKnowledgeApi.workspace_id == workspace_id, ExternalKnowledgeApi.id == api_id)
        .with_for_update()
    )
    if row is None:
        raise ExternalApiNotFoundError
    return row


def _stored(row: ExternalKnowledgeApi) -> StoredExternalApi:
    return StoredExternalApi(
        name=row.name,
        endpoint=row.endpoint,
        encrypted_api_key=row.encrypted_api_key,
        identity_mode=row.identity_mode,
        timeout_seconds=row.timeout_seconds,
        created_by=AccountId(row.created_by) if row.created_by else None,
    )
