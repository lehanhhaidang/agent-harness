"""SQL implementation of `DeploymentStore`. Every statement filters by `workspace_id`."""

from collections.abc import Sequence
from typing import Any, cast
from uuid import UUID

from sqlalchemy import CursorResult, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.deployments import RoleMatchMode
from libs.caller import AppId, DeploymentId, RoleId, WorkspaceId
from libs.clock import utcnow
from models import App, AppRole, Deployment, DeploymentRoleMapping, DeploymentSigningKey
from services.apps.contracts import AppNotFoundError
from services.deployments.contracts import (
    AppRoleSummary,
    DeploymentNotFoundError,
    DeploymentRecord,
    RoleMappingEntry,
    RoleMappingInput,
    SigningKeyConflictError,
    SigningKeyId,
    SigningKeyLimitReachedError,
    SigningKeyNotFoundError,
    SigningKeyRecord,
    UnknownDeploymentRolesError,
    ValidatedSigningKey,
)


def _key_record(row: DeploymentSigningKey) -> SigningKeyRecord:
    return SigningKeyRecord(
        id=SigningKeyId(row.id),
        kid=row.kid,
        label=row.label,
        jwk_thumbprint=row.jwk_thumbprint,
        public_jwk=dict(row.public_jwk),
        created_at=row.created_at,
    )


def _deployment_record(
    row: Deployment,
    keys: Sequence[SigningKeyRecord],
    mappings: Sequence[RoleMappingEntry],
) -> DeploymentRecord:
    return DeploymentRecord(
        id=DeploymentId(row.id),
        app_id=AppId(row.app_id),
        kind=row.kind,
        name=row.name,
        code=row.code,
        enabled=row.enabled,
        site_key=row.site_key,
        allowed_origins=tuple(row.allowed_origins),
        anonymous_enabled=row.anonymous_enabled,
        anonymous_role_id=RoleId(row.anonymous_role_id) if row.anonymous_role_id else None,
        jwt_issuer=row.jwt_issuer,
        jwt_audience=row.jwt_audience,
        jwks_url=row.jwks_url,
        roles_claim=row.roles_claim,
        role_match_mode=row.role_match_mode,
        signing_keys=tuple(keys),
        role_mappings=tuple(mappings),
        created_at=row.created_at,
    )


class SqlDeploymentStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def list_by_app(self, workspace_id: WorkspaceId, app_id: AppId) -> list[DeploymentRecord]:
        with self._sessions() as session:
            if session.scalar(select(App.id).where(App.workspace_id == workspace_id, App.id == app_id)) is None:
                raise AppNotFoundError
            deployments = list(
                session.scalars(
                    select(Deployment)
                    .where(Deployment.workspace_id == workspace_id, Deployment.app_id == app_id)
                    .order_by(Deployment.created_at)
                )
            )
            if not deployments:
                return []
            dep_ids = [dep.id for dep in deployments]
            keys_by_dep = self._load_keys(session, workspace_id, dep_ids)
            mappings_by_dep = self._load_mappings(session, workspace_id, dep_ids)
            return [
                _deployment_record(dep, keys_by_dep.get(dep.id, ()), mappings_by_dep.get(dep.id, ()))
                for dep in deployments
            ]

    def get_deployment(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> DeploymentRecord:
        with self._sessions() as session:
            dep = self._load_deployment(session, workspace_id, deployment_id)
            keys = self._load_keys(session, workspace_id, [dep.id]).get(dep.id, ())
            mappings = self._load_mappings(session, workspace_id, [dep.id]).get(dep.id, ())
            return _deployment_record(dep, keys, mappings)

    def list_app_roles(self, workspace_id: WorkspaceId, app_id: AppId) -> list[AppRoleSummary]:
        statement = (
            select(AppRole.id, AppRole.name, AppRole.published_version)
            .where(AppRole.workspace_id == workspace_id, AppRole.app_id == app_id)
            .order_by(AppRole.created_at)
        )
        with self._sessions() as session:
            return [
                AppRoleSummary(id=RoleId(rid), name=name, prompt_published=pub is not None)
                for rid, name, pub in session.execute(statement).all()
            ]

    def add_signing_key(
        self,
        workspace_id: WorkspaceId,
        deployment_id: DeploymentId,
        *,
        label: str,
        key: ValidatedSigningKey,
        max_keys: int,
    ) -> SigningKeyRecord:
        try:
            with self._sessions.begin() as session:
                dep = self._load_deployment(session, workspace_id, deployment_id, for_update=True)
                existing_count = session.scalar(
                    select(func.count(DeploymentSigningKey.id)).where(
                        DeploymentSigningKey.workspace_id == workspace_id,
                        DeploymentSigningKey.deployment_id == dep.id,
                    )
                )
                if (existing_count or 0) >= max_keys:
                    raise SigningKeyLimitReachedError
                row = DeploymentSigningKey(
                    workspace_id=workspace_id,
                    app_id=dep.app_id,
                    deployment_id=dep.id,
                    kid=key.kid,
                    label=label,
                    jwk_thumbprint=key.jwk_thumbprint,
                    public_jwk=dict(key.public_jwk),
                )
                session.add(row)
                session.flush()
                return _key_record(row)
        except IntegrityError as error:
            raise SigningKeyConflictError from error

    def delete_signing_key(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, key_id: SigningKeyId) -> None:
        with self._sessions.begin() as session:
            self._load_deployment(session, workspace_id, deployment_id)
            statement = delete(DeploymentSigningKey).where(
                DeploymentSigningKey.workspace_id == workspace_id,
                DeploymentSigningKey.deployment_id == deployment_id,
                DeploymentSigningKey.id == key_id,
            )
            if cast(CursorResult[Any], session.execute(statement)).rowcount == 0:
                raise SigningKeyNotFoundError

    def set_role_mapping(
        self,
        workspace_id: WorkspaceId,
        deployment_id: DeploymentId,
        *,
        mode: RoleMatchMode,
        mappings: Sequence[RoleMappingInput],
    ) -> DeploymentRecord:
        with self._sessions.begin() as session:
            dep = self._load_deployment(session, workspace_id, deployment_id, for_update=True)
            role_names = self._verify_app_roles(session, workspace_id, AppId(dep.app_id), mappings)
            dep.role_match_mode = mode
            dep.updated_at = utcnow()
            session.execute(
                delete(DeploymentRoleMapping).where(
                    DeploymentRoleMapping.workspace_id == workspace_id,
                    DeploymentRoleMapping.deployment_id == dep.id,
                )
            )
            for item in mappings:
                session.add(
                    DeploymentRoleMapping(
                        workspace_id=workspace_id,
                        app_id=dep.app_id,
                        deployment_id=dep.id,
                        external_role=item.external_role,
                        role_id=item.role_id,
                    )
                )
            session.flush()
            keys = self._load_keys(session, workspace_id, [dep.id]).get(dep.id, ())
            entries = [
                RoleMappingEntry(
                    external_role=item.external_role,
                    role_id=item.role_id,
                    role_name=role_names[item.role_id],
                )
                for item in mappings
            ]
            return _deployment_record(dep, keys, entries)

    @staticmethod
    def _load_deployment(
        session: Session,
        workspace_id: WorkspaceId,
        deployment_id: DeploymentId,
        *,
        for_update: bool = False,
    ) -> Deployment:
        statement = select(Deployment).where(
            Deployment.workspace_id == workspace_id,
            Deployment.id == deployment_id,
        )
        if for_update:
            statement = statement.with_for_update()
        dep = session.scalar(statement)
        if dep is None:
            raise DeploymentNotFoundError
        return dep

    @staticmethod
    def _verify_app_roles(
        session: Session,
        workspace_id: WorkspaceId,
        app_id: AppId,
        mappings: Sequence[RoleMappingInput],
    ) -> dict[RoleId, str]:
        if not mappings:
            return {}
        requested = {item.role_id for item in mappings}
        rows = session.execute(
            select(AppRole.id, AppRole.name).where(
                AppRole.workspace_id == workspace_id,
                AppRole.app_id == app_id,
                AppRole.id.in_(requested),
            )
        ).all()
        found = {RoleId(rid): name for rid, name in rows}
        if len(found) != len(requested):
            raise UnknownDeploymentRolesError
        return found

    @staticmethod
    def _load_keys(
        session: Session, workspace_id: WorkspaceId, dep_ids: Sequence[UUID]
    ) -> dict[UUID, list[SigningKeyRecord]]:
        rows = session.scalars(
            select(DeploymentSigningKey)
            .where(
                DeploymentSigningKey.workspace_id == workspace_id,
                DeploymentSigningKey.deployment_id.in_(dep_ids),
            )
            .order_by(DeploymentSigningKey.created_at)
        )
        grouped: dict[UUID, list[SigningKeyRecord]] = {}
        for row in rows:
            grouped.setdefault(row.deployment_id, []).append(_key_record(row))
        return grouped

    @staticmethod
    def _load_mappings(
        session: Session, workspace_id: WorkspaceId, dep_ids: Sequence[UUID]
    ) -> dict[UUID, list[RoleMappingEntry]]:
        statement = (
            select(
                DeploymentRoleMapping.deployment_id,
                DeploymentRoleMapping.external_role,
                DeploymentRoleMapping.role_id,
                AppRole.name,
            )
            .join(
                AppRole,
                (AppRole.id == DeploymentRoleMapping.role_id)
                & (AppRole.workspace_id == DeploymentRoleMapping.workspace_id),
            )
            .where(
                DeploymentRoleMapping.workspace_id == workspace_id,
                DeploymentRoleMapping.deployment_id.in_(dep_ids),
            )
            .order_by(DeploymentRoleMapping.created_at)
        )
        grouped: dict[UUID, list[RoleMappingEntry]] = {}
        for dep_id, ext_role, role_id, role_name in session.execute(statement).all():
            grouped.setdefault(dep_id, []).append(
                RoleMappingEntry(external_role=ext_role, role_id=RoleId(role_id), role_name=role_name)
            )
        return grouped
