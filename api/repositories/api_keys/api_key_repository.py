"""SQL implementation of `ApiKeyStore`."""

from datetime import datetime

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from enums.deployments import DeploymentKind
from libs.caller import AppId, DeploymentId, WorkspaceId
from models import Deployment, DeploymentApiKey
from repositories.workspace_access import workspace_open
from services.api_keys.contracts import (
    ApiKeyId,
    ApiKeyLimitReachedError,
    ApiKeyNotFoundError,
    ApiKeyPrincipal,
    ApiKeyRecord,
    NewApiKey,
)
from services.deployments.contracts import DeploymentNotFoundError, InvalidDeploymentKindError


class SqlApiKeyStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def create(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, key: NewApiKey, *, max_keys: int
    ) -> ApiKeyRecord:
        with self._sessions.begin() as session:
            dep = _api_deployment(session, workspace_id, deployment_id, for_update=True)
            count = session.scalar(
                select(func.count()).where(
                    DeploymentApiKey.workspace_id == workspace_id, DeploymentApiKey.deployment_id == dep.id
                )
            )
            if (count or 0) >= max_keys:
                raise ApiKeyLimitReachedError
            row = DeploymentApiKey(
                workspace_id=workspace_id,
                app_id=dep.app_id,
                deployment_id=dep.id,
                name=key.name,
                identity_mode=key.identity_mode,
                key_prefix=key.key_prefix,
                key_hash=key.key_hash,
            )
            session.add(row)
            session.flush()
            return _record(row)

    def list_keys(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> list[ApiKeyRecord]:
        with self._sessions() as session:
            dep = _api_deployment(session, workspace_id, deployment_id)
            rows = list(
                session.scalars(
                    select(DeploymentApiKey)
                    .where(DeploymentApiKey.workspace_id == workspace_id, DeploymentApiKey.deployment_id == dep.id)
                    .order_by(DeploymentApiKey.created_at)
                )
            )
            return [_record(row) for row in rows]

    def delete(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, key_id: ApiKeyId) -> None:
        with self._sessions.begin() as session:
            result = session.execute(
                delete(DeploymentApiKey).where(
                    DeploymentApiKey.workspace_id == workspace_id,
                    DeploymentApiKey.deployment_id == deployment_id,
                    DeploymentApiKey.id == key_id,
                )
            )
            if not getattr(result, "rowcount", 0):
                raise ApiKeyNotFoundError

    def find_by_hash(self, key_hash: str) -> ApiKeyPrincipal | None:
        statement = (
            select(DeploymentApiKey)
            .join(
                Deployment,
                (Deployment.id == DeploymentApiKey.deployment_id)
                & (Deployment.workspace_id == DeploymentApiKey.workspace_id),
            )
            .where(
                DeploymentApiKey.key_hash == key_hash,
                Deployment.kind == DeploymentKind.API,
                Deployment.enabled.is_(True),
                workspace_open(Deployment.workspace_id),
            )
        )
        with self._sessions() as session:
            row = session.scalar(statement)
            if row is None:
                return None
            return ApiKeyPrincipal(
                key_id=ApiKeyId(row.id),
                workspace_id=WorkspaceId(row.workspace_id),
                app_id=AppId(row.app_id),
                deployment_id=DeploymentId(row.deployment_id),
                identity_mode=row.identity_mode,
                last_used_at=row.last_used_at,
            )

    def touch(self, key_id: ApiKeyId, now: datetime, older_than: datetime) -> None:
        with self._sessions.begin() as session:
            session.execute(
                update(DeploymentApiKey)
                .where(
                    DeploymentApiKey.id == key_id,
                    or_(DeploymentApiKey.last_used_at.is_(None), DeploymentApiKey.last_used_at < older_than),
                )
                .values(last_used_at=now)
            )


def _api_deployment(
    session: Session, workspace_id: WorkspaceId, deployment_id: DeploymentId, *, for_update: bool = False
) -> Deployment:
    statement = select(Deployment).where(Deployment.workspace_id == workspace_id, Deployment.id == deployment_id)
    if for_update:
        statement = statement.with_for_update()
    dep = session.scalar(statement)
    if dep is None:
        raise DeploymentNotFoundError
    if dep.kind is not DeploymentKind.API:
        raise InvalidDeploymentKindError
    return dep


def _record(row: DeploymentApiKey) -> ApiKeyRecord:
    return ApiKeyRecord(
        id=ApiKeyId(row.id),
        deployment_id=DeploymentId(row.deployment_id),
        name=row.name,
        identity_mode=row.identity_mode,
        key_prefix=row.key_prefix,
        created_at=row.created_at,
        last_used_at=row.last_used_at,
    )
