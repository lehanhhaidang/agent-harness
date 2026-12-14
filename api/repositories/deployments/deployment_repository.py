"""SQL implementation of `DeploymentStore`. Every statement filters by `workspace_id`."""

from collections.abc import Sequence
from typing import Any, cast
from uuid import UUID

from sqlalchemy import CursorResult, delete, exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from domain.appearance import appearance_from_dict, appearance_to_dict
from enums.accounts import WorkspaceRole
from enums.deployments import HIDDEN_DEPLOYMENT_KINDS, DeploymentKind, RoleMatchMode, StandaloneAccessMode
from libs.caller import AccountId, AppId, DeploymentId, EndUserId, RoleId, WorkspaceId
from libs.clock import utcnow
from models import App, AppRole, Deployment, DeploymentRoleMapping, DeploymentSigningKey, EndUser, Workspace
from services.apps.contracts import AppNotFoundError, RoleNotFoundError
from services.deployments.contracts import (
    RATE_LIMIT_FIELDS,
    ActiveConsoleDeployment,
    ApiDeploymentInput,
    AppRoleSummary,
    ChatPage,
    ConsoleDeploymentInput,
    DeploymentLimitReachedError,
    DeploymentNotFoundError,
    DeploymentRecord,
    InvalidDeploymentKindError,
    NewDeployment,
    PlaygroundTarget,
    PrimaryDeploymentError,
    PrivateStandaloneTarget,
    RateLimitValues,
    RoleMappingEntry,
    RoleMappingInput,
    SigningKeyConflictError,
    SigningKeyId,
    SigningKeyLimitReachedError,
    SigningKeyNotFoundError,
    SigningKeyRecord,
    StandaloneDeploymentInput,
    UnknownDeploymentRolesError,
    ValidatedSigningKey,
    WidgetSettingsInput,
)

DEFAULT_CONSOLE_NAME = "Admin console"
DEFAULT_STANDALONE_NAME = "Standalone chat"
PLAYGROUND_NAME = "Playground"
ACCOUNT_SUBJECT_PREFIX = "account:"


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
        history_enabled=row.history_enabled,
        appearance=appearance_from_dict(row.appearance),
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
                    .where(
                        Deployment.workspace_id == workspace_id,
                        Deployment.app_id == app_id,
                        Deployment.kind.not_in(HIDDEN_DEPLOYMENT_KINDS),
                    )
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

    def get_rate_limits(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> RateLimitValues:
        with self._sessions() as session:
            return rate_limit_values(self._load_deployment(session, workspace_id, deployment_id).rate_limits)

    def set_rate_limits(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, values: RateLimitValues
    ) -> RateLimitValues:
        with self._sessions.begin() as session:
            dep = self._load_deployment(session, workspace_id, deployment_id, for_update=True)
            dep.rate_limits = {
                name: value for name in RATE_LIMIT_FIELDS if (value := getattr(values, name)) is not None
            }
            return rate_limit_values(dep.rate_limits)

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

    def upsert_console_deployment(
        self,
        workspace_id: WorkspaceId,
        app_id: AppId,
        *,
        default_code: str,
        data: ConsoleDeploymentInput,
    ) -> DeploymentRecord:
        requested = [
            RoleMappingInput(external_role=ws_role.value, role_id=role_id)
            for ws_role, role_id in (
                (WorkspaceRole.OWNER, data.owner_role_id),
                (WorkspaceRole.ADMIN, data.admin_role_id),
            )
            if role_id is not None
        ]
        now = utcnow()
        with self._sessions.begin() as session:
            session.scalar(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())
            if session.scalar(select(App.id).where(App.workspace_id == workspace_id, App.id == app_id)) is None:
                raise AppNotFoundError
            role_names = self._verify_app_roles(session, workspace_id, app_id, requested)
            if data.enabled:
                session.execute(
                    update(Deployment)
                    .where(
                        Deployment.workspace_id == workspace_id,
                        Deployment.kind == DeploymentKind.CONSOLE,
                        Deployment.enabled.is_(True),
                        Deployment.app_id != app_id,
                    )
                    .values(enabled=False, updated_at=now)
                )
            dep = self._get_or_create_console_row(session, workspace_id, app_id, default_code, data.enabled)
            session.execute(
                delete(DeploymentRoleMapping).where(
                    DeploymentRoleMapping.workspace_id == workspace_id,
                    DeploymentRoleMapping.deployment_id == dep.id,
                )
            )
            for item in requested:
                session.add(
                    DeploymentRoleMapping(
                        workspace_id=workspace_id,
                        app_id=app_id,
                        deployment_id=dep.id,
                        external_role=item.external_role,
                        role_id=item.role_id,
                    )
                )
            session.flush()
            entries = [
                RoleMappingEntry(
                    external_role=item.external_role,
                    role_id=item.role_id,
                    role_name=role_names[item.role_id],
                )
                for item in requested
            ]
            return _deployment_record(dep, (), entries)

    def find_active_console(
        self, workspace_id: WorkspaceId, workspace_role: WorkspaceRole
    ) -> ActiveConsoleDeployment | None:
        statement = (
            select(Deployment.id, Deployment.app_id, App.name, Deployment.code, AppRole.name, AppRole.id)
            .join(App, (App.id == Deployment.app_id) & (App.workspace_id == Deployment.workspace_id))
            .join(
                DeploymentRoleMapping,
                (DeploymentRoleMapping.deployment_id == Deployment.id)
                & (DeploymentRoleMapping.workspace_id == Deployment.workspace_id)
                & (DeploymentRoleMapping.external_role == workspace_role.value),
            )
            .join(
                AppRole,
                (AppRole.id == DeploymentRoleMapping.role_id) & (AppRole.workspace_id == Deployment.workspace_id),
            )
            .where(
                Deployment.workspace_id == workspace_id,
                Deployment.kind == DeploymentKind.CONSOLE,
                Deployment.enabled.is_(True),
            )
        )
        with self._sessions() as session:
            found = session.execute(statement).first()
            if found is None:
                return None
            dep_id, app_id, app_name, code, role_name, role_id = found
            return ActiveConsoleDeployment(
                id=DeploymentId(dep_id),
                app_id=AppId(app_id),
                app_name=app_name,
                code=code,
                role=role_name,
                role_id=RoleId(role_id),
            )

    def ensure_playground(self, workspace_id: WorkspaceId, role_id: RoleId, *, default_code: str) -> PlaygroundTarget:
        with self._sessions.begin() as session:
            role = session.scalar(select(AppRole).where(AppRole.workspace_id == workspace_id, AppRole.id == role_id))
            if role is None:
                raise RoleNotFoundError
            session.execute(select(App.id).where(App.id == role.app_id).with_for_update())
            deployment = session.scalar(
                select(Deployment).where(
                    Deployment.workspace_id == workspace_id,
                    Deployment.app_id == role.app_id,
                    Deployment.kind == DeploymentKind.PLAYGROUND,
                )
            )
            if deployment is None:
                deployment = Deployment(
                    workspace_id=workspace_id,
                    app_id=role.app_id,
                    kind=DeploymentKind.PLAYGROUND,
                    name=PLAYGROUND_NAME,
                    code=default_code,
                    history_enabled=False,
                )
                session.add(deployment)
                session.flush()
            return PlaygroundTarget(
                id=DeploymentId(deployment.id),
                app_id=AppId(role.app_id),
                code=deployment.code,
                role=role.name,
                role_id=RoleId(role.id),
            )

    def has_enabled_console(self, workspace_id: WorkspaceId) -> bool:
        statement = select(
            exists().where(
                Deployment.workspace_id == workspace_id,
                Deployment.kind == DeploymentKind.CONSOLE,
                Deployment.enabled.is_(True),
            )
        )
        with self._sessions() as session:
            return bool(session.scalar(statement))

    def upsert_account_end_user(
        self,
        workspace_id: WorkspaceId,
        app_id: AppId,
        deployment_id: DeploymentId,
        account_id: AccountId,
    ) -> EndUserId:
        subject = f"{ACCOUNT_SUBJECT_PREFIX}{account_id}"
        existing = self._touch_end_user(workspace_id, deployment_id, subject, account_id)
        if existing is not None:
            return existing
        try:
            with self._sessions.begin() as session:
                row = EndUser(
                    workspace_id=workspace_id,
                    app_id=app_id,
                    deployment_id=deployment_id,
                    account_id=account_id,
                    subject=subject,
                    is_anonymous=False,
                    last_seen_at=utcnow(),
                )
                session.add(row)
                session.flush()
                return EndUserId(row.id)
        except IntegrityError:
            winner = self._touch_end_user(workspace_id, deployment_id, subject, account_id)
            if winner is None:
                raise
            return winner

    def upsert_standalone_deployment(
        self,
        workspace_id: WorkspaceId,
        app_id: AppId,
        *,
        default_code: str,
        data: StandaloneDeploymentInput,
    ) -> DeploymentRecord:
        is_public = data.access_mode is StandaloneAccessMode.PUBLIC
        mappings = [] if is_public else _workspace_role_mappings(data)
        roles_to_check = list(mappings)
        if is_public and data.anonymous_role_id is not None:
            roles_to_check.append(RoleMappingInput(external_role="_public", role_id=data.anonymous_role_id))
        with self._sessions.begin() as session:
            if session.scalar(select(App.id).where(App.workspace_id == workspace_id, App.id == app_id)) is None:
                raise AppNotFoundError
            role_names = self._verify_app_roles(session, workspace_id, app_id, roles_to_check)
            dep = self._get_or_create_standalone_row(session, workspace_id, app_id, default_code, data)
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
                        app_id=app_id,
                        deployment_id=dep.id,
                        external_role=item.external_role,
                        role_id=item.role_id,
                    )
                )
            session.flush()
            entries = [
                RoleMappingEntry(
                    external_role=item.external_role,
                    role_id=item.role_id,
                    role_name=role_names[item.role_id],
                )
                for item in mappings
            ]
            return _deployment_record(dep, (), entries)

    def create_deployment(
        self, workspace_id: WorkspaceId, app_id: AppId, new: NewDeployment, *, max_per_app: int
    ) -> DeploymentRecord:
        with self._sessions.begin() as session:
            app = session.scalar(
                select(App).where(App.workspace_id == workspace_id, App.id == app_id).with_for_update()
            )
            if app is None:
                raise AppNotFoundError
            count = session.scalar(
                select(func.count()).where(Deployment.workspace_id == workspace_id, Deployment.app_id == app_id)
            )
            if (count or 0) >= max_per_app:
                raise DeploymentLimitReachedError
            dep = Deployment(
                workspace_id=workspace_id,
                app_id=app_id,
                kind=new.kind,
                name=new.name,
                code=new.code,
                enabled=False,
                site_key=new.site_key,
                allowed_origins=[],
                anonymous_enabled=False,
                anonymous_role_id=None,
                role_match_mode=RoleMatchMode.EXPLICIT
                if new.kind is DeploymentKind.STANDALONE
                else RoleMatchMode.DIRECT,
            )
            session.add(dep)
            session.flush()
            return _deployment_record(dep, (), ())

    def save_widget(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, data: WidgetSettingsInput
    ) -> DeploymentRecord:
        with self._sessions.begin() as session:
            dep = self._load_kind(session, workspace_id, deployment_id, DeploymentKind.WIDGET)
            if data.anonymous_role_id is not None:
                self._verify_app_roles(
                    session,
                    workspace_id,
                    AppId(dep.app_id),
                    [RoleMappingInput(external_role="_anonymous", role_id=data.anonymous_role_id)],
                )
            dep.name = data.name
            dep.enabled = data.enabled
            dep.history_enabled = data.history_enabled
            dep.allowed_origins = list(data.allowed_origins)
            dep.anonymous_enabled = data.anonymous_enabled
            dep.anonymous_role_id = data.anonymous_role_id
            dep.jwt_issuer = data.jwt_issuer
            dep.jwt_audience = data.jwt_audience
            dep.jwks_url = data.jwks_url
            dep.roles_claim = data.roles_claim
            dep.appearance = appearance_to_dict(data.appearance)
            dep.updated_at = utcnow()
            session.flush()
            return self._record(session, workspace_id, dep)

    def save_standalone(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, name: str, data: StandaloneDeploymentInput
    ) -> DeploymentRecord:
        is_public = data.access_mode is StandaloneAccessMode.PUBLIC
        mappings = [] if is_public else _workspace_role_mappings(data)
        roles_to_check = list(mappings)
        if is_public and data.anonymous_role_id is not None:
            roles_to_check.append(RoleMappingInput(external_role="_public", role_id=data.anonymous_role_id))
        with self._sessions.begin() as session:
            dep = self._load_kind(session, workspace_id, deployment_id, DeploymentKind.STANDALONE)
            self._verify_app_roles(session, workspace_id, AppId(dep.app_id), roles_to_check)
            dep.name = name
            dep.enabled = data.enabled
            dep.anonymous_enabled = is_public
            dep.anonymous_role_id = data.anonymous_role_id if is_public else None
            dep.history_enabled = data.history_enabled
            dep.role_match_mode = RoleMatchMode.EXPLICIT
            dep.appearance = appearance_to_dict(data.appearance)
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
            return self._record(session, workspace_id, dep)

    def save_api(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, data: ApiDeploymentInput
    ) -> DeploymentRecord:
        with self._sessions.begin() as session:
            dep = self._load_kind(session, workspace_id, deployment_id, DeploymentKind.API)
            dep.name = data.name
            dep.enabled = data.enabled
            dep.history_enabled = data.history_enabled
            dep.updated_at = utcnow()
            session.flush()
            return self._record(session, workspace_id, dep)

    def rotate_site_key(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, site_key: str
    ) -> DeploymentRecord:
        with self._sessions.begin() as session:
            dep = self._load_kind(session, workspace_id, deployment_id, DeploymentKind.WIDGET)
            dep.site_key = site_key
            dep.updated_at = utcnow()
            session.flush()
            return self._record(session, workspace_id, dep)

    def delete_deployment(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> None:
        with self._sessions.begin() as session:
            dep = self._load_deployment(session, workspace_id, deployment_id, for_update=True)
            if dep.kind is DeploymentKind.CONSOLE:
                raise InvalidDeploymentKindError
            if dep.kind is DeploymentKind.WIDGET:
                primary = session.scalar(
                    select(Deployment.id)
                    .where(
                        Deployment.workspace_id == workspace_id,
                        Deployment.app_id == dep.app_id,
                        Deployment.kind == DeploymentKind.WIDGET,
                    )
                    .order_by(Deployment.created_at, Deployment.id)
                    .limit(1)
                )
                if primary == dep.id:
                    raise PrimaryDeploymentError
            session.delete(dep)

    def _load_kind(
        self, session: Session, workspace_id: WorkspaceId, deployment_id: DeploymentId, kind: DeploymentKind
    ) -> Deployment:
        dep = self._load_deployment(session, workspace_id, deployment_id, for_update=True)
        if dep.kind is not kind:
            raise InvalidDeploymentKindError
        return dep

    def _record(self, session: Session, workspace_id: WorkspaceId, dep: Deployment) -> DeploymentRecord:
        keys = self._load_keys(session, workspace_id, [dep.id]).get(dep.id, ())
        mappings = self._load_mappings(session, workspace_id, [dep.id]).get(dep.id, ())
        return _deployment_record(dep, keys, mappings)

    def list_chat_pages(self, workspace_id: WorkspaceId, workspace_role: WorkspaceRole) -> list[ChatPage]:
        statement = (
            select(App.name, Deployment.name, Deployment.code)
            .join(App, (App.id == Deployment.app_id) & (App.workspace_id == Deployment.workspace_id))
            .join(
                DeploymentRoleMapping,
                (DeploymentRoleMapping.deployment_id == Deployment.id)
                & (DeploymentRoleMapping.workspace_id == Deployment.workspace_id),
            )
            .where(
                Deployment.workspace_id == workspace_id,
                Deployment.kind == DeploymentKind.STANDALONE,
                Deployment.enabled.is_(True),
                Deployment.anonymous_enabled.is_(False),
                DeploymentRoleMapping.external_role == workspace_role.value,
            )
            .order_by(App.name, Deployment.created_at)
        )
        with self._sessions() as session:
            return [
                ChatPage(app_name=app_name, deployment_name=name, code=code)
                for app_name, name, code in session.execute(statement).all()
            ]

    def upsert_api_deployment(
        self, workspace_id: WorkspaceId, app_id: AppId, *, default_code: str, data: ApiDeploymentInput
    ) -> DeploymentRecord:
        with self._sessions.begin() as session:
            if session.scalar(select(App.id).where(App.workspace_id == workspace_id, App.id == app_id)) is None:
                raise AppNotFoundError
            dep = session.scalars(
                select(Deployment)
                .where(
                    Deployment.workspace_id == workspace_id,
                    Deployment.app_id == app_id,
                    Deployment.kind == DeploymentKind.API,
                )
                .order_by(Deployment.created_at)
                .with_for_update()
            ).first()
            if dep is None:
                dep = Deployment(
                    workspace_id=workspace_id,
                    app_id=app_id,
                    kind=DeploymentKind.API,
                    name=data.name,
                    code=default_code,
                    enabled=data.enabled,
                    site_key=None,
                    allowed_origins=[],
                    history_enabled=data.history_enabled,
                )
                session.add(dep)
            else:
                dep.name = data.name
                dep.enabled = data.enabled
                dep.history_enabled = data.history_enabled
                dep.updated_at = utcnow()
            session.flush()
            keys = self._load_keys(session, workspace_id, [dep.id]).get(dep.id, ())
            mappings = self._load_mappings(session, workspace_id, [dep.id]).get(dep.id, ())
            return _deployment_record(dep, keys, mappings)

    def find_standalone_for_account(
        self,
        workspace_id: WorkspaceId,
        code: str,
        workspace_role: WorkspaceRole,
    ) -> PrivateStandaloneTarget | None:
        dep_stmt = select(Deployment).where(
            Deployment.workspace_id == workspace_id,
            Deployment.code == code,
            Deployment.kind == DeploymentKind.STANDALONE,
            Deployment.enabled.is_(True),
        )
        with self._sessions() as session:
            dep = session.scalar(dep_stmt)
            if dep is None:
                return None
            mode = StandaloneAccessMode.PUBLIC if dep.anonymous_enabled else StandaloneAccessMode.PRIVATE
            role_row = session.execute(
                select(AppRole.name, AppRole.id)
                .join(
                    DeploymentRoleMapping,
                    (DeploymentRoleMapping.role_id == AppRole.id)
                    & (DeploymentRoleMapping.workspace_id == AppRole.workspace_id),
                )
                .where(
                    DeploymentRoleMapping.workspace_id == workspace_id,
                    DeploymentRoleMapping.deployment_id == dep.id,
                    DeploymentRoleMapping.external_role == workspace_role.value,
                )
            ).first()
            return PrivateStandaloneTarget(
                id=DeploymentId(dep.id),
                app_id=AppId(dep.app_id),
                access_mode=mode,
                mapped_role=role_row[0] if role_row else None,
                mapped_role_id=RoleId(role_row[1]) if role_row else None,
            )

    def _touch_end_user(
        self,
        workspace_id: WorkspaceId,
        deployment_id: DeploymentId,
        subject: str,
        account_id: AccountId,
    ) -> EndUserId | None:
        lookup = select(EndUser.id).where(
            EndUser.workspace_id == workspace_id,
            EndUser.deployment_id == deployment_id,
            EndUser.subject == subject,
        )
        with self._sessions.begin() as session:
            found = session.scalar(lookup)
            if found is None:
                return None
            session.execute(
                update(EndUser)
                .where(EndUser.workspace_id == workspace_id, EndUser.id == found)
                .values(account_id=account_id, last_seen_at=utcnow())
            )
            return EndUserId(found)

    @staticmethod
    def _get_or_create_console_row(
        session: Session,
        workspace_id: WorkspaceId,
        app_id: AppId,
        default_code: str,
        enabled: bool,
    ) -> Deployment:
        existing = session.scalar(
            select(Deployment)
            .where(
                Deployment.workspace_id == workspace_id,
                Deployment.app_id == app_id,
                Deployment.kind == DeploymentKind.CONSOLE,
            )
            .with_for_update()
        )
        if existing is not None:
            existing.enabled = enabled
            existing.role_match_mode = RoleMatchMode.EXPLICIT
            existing.updated_at = utcnow()
            return existing
        created = Deployment(
            workspace_id=workspace_id,
            app_id=app_id,
            kind=DeploymentKind.CONSOLE,
            name=DEFAULT_CONSOLE_NAME,
            code=default_code,
            enabled=enabled,
            site_key=None,
            allowed_origins=[],
            anonymous_enabled=False,
            anonymous_role_id=None,
            role_match_mode=RoleMatchMode.EXPLICIT,
        )
        session.add(created)
        session.flush()
        return created

    @staticmethod
    def _get_or_create_standalone_row(
        session: Session,
        workspace_id: WorkspaceId,
        app_id: AppId,
        default_code: str,
        data: StandaloneDeploymentInput,
    ) -> Deployment:
        is_public = data.access_mode is StandaloneAccessMode.PUBLIC
        anon_role = data.anonymous_role_id if is_public else None
        existing = session.scalars(
            select(Deployment)
            .where(
                Deployment.workspace_id == workspace_id,
                Deployment.app_id == app_id,
                Deployment.kind == DeploymentKind.STANDALONE,
            )
            .order_by(Deployment.created_at)
            .with_for_update()
        ).first()
        if existing is not None:
            existing.enabled = data.enabled
            existing.anonymous_enabled = is_public
            existing.anonymous_role_id = anon_role
            existing.history_enabled = data.history_enabled
            existing.role_match_mode = RoleMatchMode.EXPLICIT
            existing.updated_at = utcnow()
            return existing
        created = Deployment(
            workspace_id=workspace_id,
            app_id=app_id,
            kind=DeploymentKind.STANDALONE,
            name=DEFAULT_STANDALONE_NAME,
            code=default_code,
            enabled=data.enabled,
            site_key=None,
            allowed_origins=[],
            anonymous_enabled=is_public,
            anonymous_role_id=anon_role,
            role_match_mode=RoleMatchMode.EXPLICIT,
            history_enabled=data.history_enabled,
        )
        session.add(created)
        session.flush()
        return created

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
            Deployment.kind.not_in(HIDDEN_DEPLOYMENT_KINDS),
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


def rate_limit_values(saved: dict[str, int]) -> RateLimitValues:
    return RateLimitValues(**{name: int(saved[name]) for name in RATE_LIMIT_FIELDS if name in saved})


def _workspace_role_mappings(data: StandaloneDeploymentInput) -> list[RoleMappingInput]:
    return [
        RoleMappingInput(external_role=ws_role.value, role_id=role_id)
        for ws_role, role_id in (
            (WorkspaceRole.OWNER, data.owner_role_id),
            (WorkspaceRole.ADMIN, data.admin_role_id),
            (WorkspaceRole.MEMBER, data.member_role_id),
        )
        if role_id is not None
    ]
