"""SQL implementation of `ApiKeyStore`."""

from datetime import datetime

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from enums.deployments import DeploymentKind
from libs.caller import AppId, DeploymentId, RoleId, WorkspaceId
from models import AppRole, Deployment, DeploymentApiKey, DeploymentApiKeyRole
from services.api_keys.contracts import (
    ApiKeyId,
    ApiKeyLimitReachedError,
    ApiKeyNotFoundError,
    ApiKeyPrincipal,
    ApiKeyRecord,
    NewApiKey,
    UnknownApiKeyRolesError,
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
            if key.role_ids:
                found = set(
                    session.scalars(
                        select(AppRole.id).where(
                            AppRole.workspace_id == workspace_id,
                            AppRole.app_id == dep.app_id,
                            AppRole.id.in_(key.role_ids),
                        )
                    )
                )
                if found != set(key.role_ids):
                    raise UnknownApiKeyRolesError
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
            for role_id in key.role_ids:
                session.add(DeploymentApiKeyRole(workspace_id=workspace_id, api_key_id=row.id, role_id=role_id))
            session.flush()
            return _record(row, key.role_ids)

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
            roles = _roles_by_key(session, workspace_id, [ApiKeyId(row.id) for row in rows])
            return [_record(row, tuple(role_id for role_id, _ in roles.get(ApiKeyId(row.id), ()))) for row in rows]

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
            )
        )
        with self._sessions() as session:
            row = session.scalar(statement)
            if row is None:
                return None
            workspace_id = WorkspaceId(row.workspace_id)
            roles = _roles_by_key(session, workspace_id, [ApiKeyId(row.id)]).get(ApiKeyId(row.id), ())
            return ApiKeyPrincipal(
                key_id=ApiKeyId(row.id),
                workspace_id=workspace_id,
                app_id=AppId(row.app_id),
                deployment_id=DeploymentId(row.deployment_id),
                identity_mode=row.identity_mode,
                roles=tuple(roles),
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


def _roles_by_key(
    session: Session, workspace_id: WorkspaceId, key_ids: list[ApiKeyId]
) -> dict[ApiKeyId, list[tuple[RoleId, str]]]:
    if not key_ids:
        return {}
    rows = session.execute(
        select(DeploymentApiKeyRole.api_key_id, AppRole.id, AppRole.name)
        .join(AppRole, (AppRole.id == DeploymentApiKeyRole.role_id) & (AppRole.workspace_id == workspace_id))
        .where(DeploymentApiKeyRole.workspace_id == workspace_id, DeploymentApiKeyRole.api_key_id.in_(key_ids))
        .order_by(DeploymentApiKeyRole.created_at)
    ).all()
    result: dict[ApiKeyId, list[tuple[RoleId, str]]] = {}
    for key_id, role_id, name in rows:
        result.setdefault(ApiKeyId(key_id), []).append((RoleId(role_id), name))
    return result


def _record(row: DeploymentApiKey, role_ids: tuple[RoleId, ...]) -> ApiKeyRecord:
    return ApiKeyRecord(
        id=ApiKeyId(row.id),
        deployment_id=DeploymentId(row.deployment_id),
        name=row.name,
        identity_mode=row.identity_mode,
        role_ids=role_ids,
        key_prefix=row.key_prefix,
        created_at=row.created_at,
        last_used_at=row.last_used_at,
    )
