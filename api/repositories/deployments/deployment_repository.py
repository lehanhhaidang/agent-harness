"""SQL implementation of `DeploymentStore`. Every statement filters by `workspace_id`."""

from collections.abc import Sequence
from typing import Any, cast
from uuid import UUID

from sqlalchemy import CursorResult, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from domain.appearance import appearance_from_dict, appearance_to_dict
from enums.channels import ChannelReceiveMode
from enums.deployments import HIDDEN_DEPLOYMENT_KINDS, DeploymentKind, StandaloneAccessMode
from libs.caller import AccountId, AppId, DeploymentId, EndUserId, WorkspaceId
from libs.clock import utcnow
from models import App, ChannelConnection, Deployment, DeploymentSigningKey, EndUser, Workspace
from services.apps.contracts import AppNotFoundError
from services.channels.contracts import ConnectionId
from services.channels.settings import channel_settings_from_dict, channel_settings_to_dict
from services.deployments.contracts import (
    RATE_LIMIT_FIELDS,
    ActiveConsoleDeployment,
    ApiDeploymentInput,
    ChannelConnectionInUseError,
    ChannelDeploymentInput,
    ChatPage,
    ConsoleDeploymentInput,
    DeploymentLimitReachedError,
    DeploymentNotFoundError,
    DeploymentRecord,
    InvalidDeploymentKindError,
    NewDeployment,
    PlaygroundTarget,
    PrivateStandaloneTarget,
    RateLimitValues,
    SigningKeyConflictError,
    SigningKeyId,
    SigningKeyLimitReachedError,
    SigningKeyNotFoundError,
    SigningKeyRecord,
    StandaloneDeploymentInput,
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
    row: Deployment, keys: Sequence[SigningKeyRecord], channel: str | None = None
) -> DeploymentRecord:
    default_mode = ChannelReceiveMode.GATEWAY if channel == "discord" else ChannelReceiveMode.POLLING
    ch_settings = (
        channel_settings_from_dict(row.channel_settings, default_mode=default_mode)
        if row.kind is DeploymentKind.CHANNEL
        else None
    )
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
        jwt_issuer=row.jwt_issuer,
        jwt_audience=row.jwt_audience,
        jwks_url=row.jwks_url,
        signing_keys=tuple(keys),
        created_at=row.created_at,
        history_enabled=row.history_enabled,
        appearance=appearance_from_dict(row.appearance),
        connection_id=ConnectionId(row.connection_id) if row.connection_id is not None else None,
        channel=channel,
        channel_settings=ch_settings,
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
            channels_by_conn = self._load_channels(session, workspace_id, deployments)
            return [
                _deployment_record(dep, keys_by_dep.get(dep.id, ()), channels_by_conn.get(dep.connection_id))
                for dep in deployments
            ]

    def get_deployment(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> DeploymentRecord:
        with self._sessions() as session:
            dep = self._load_deployment(session, workspace_id, deployment_id)
            return self._record(session, workspace_id, dep)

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

    def upsert_console_deployment(
        self,
        workspace_id: WorkspaceId,
        app_id: AppId,
        *,
        default_code: str,
        data: ConsoleDeploymentInput,
    ) -> DeploymentRecord:
        now = utcnow()
        with self._sessions.begin() as session:
            session.scalar(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())
            if session.scalar(select(App.id).where(App.workspace_id == workspace_id, App.id == app_id)) is None:
                raise AppNotFoundError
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
            session.flush()
            return _deployment_record(dep, ())

    def find_active_console(self, workspace_id: WorkspaceId) -> ActiveConsoleDeployment | None:
        statement = (
            select(Deployment.id, Deployment.app_id, App.name, Deployment.code)
            .join(App, (App.id == Deployment.app_id) & (App.workspace_id == Deployment.workspace_id))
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
            dep_id, app_id, app_name, code = found
            return ActiveConsoleDeployment(id=DeploymentId(dep_id), app_id=AppId(app_id), app_name=app_name, code=code)

    def ensure_playground(self, workspace_id: WorkspaceId, app_id: AppId, *, default_code: str) -> PlaygroundTarget:
        with self._sessions.begin() as session:
            found = session.scalar(
                select(App.id).where(App.workspace_id == workspace_id, App.id == app_id).with_for_update()
            )
            if found is None:
                raise AppNotFoundError
            deployment = session.scalar(
                select(Deployment).where(
                    Deployment.workspace_id == workspace_id,
                    Deployment.app_id == app_id,
                    Deployment.kind == DeploymentKind.PLAYGROUND,
                )
            )
            if deployment is None:
                deployment = Deployment(
                    workspace_id=workspace_id,
                    app_id=app_id,
                    kind=DeploymentKind.PLAYGROUND,
                    name=PLAYGROUND_NAME,
                    code=default_code,
                    history_enabled=False,
                )
                session.add(deployment)
                session.flush()
            return PlaygroundTarget(id=DeploymentId(deployment.id), app_id=app_id, code=deployment.code)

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
        with self._sessions.begin() as session:
            if session.scalar(select(App.id).where(App.workspace_id == workspace_id, App.id == app_id)) is None:
                raise AppNotFoundError
            dep = self._get_or_create_standalone_row(session, workspace_id, app_id, default_code, data)
            session.flush()
            return _deployment_record(dep, ())

    def create_deployment(
        self, workspace_id: WorkspaceId, app_id: AppId, new: NewDeployment, *, max_per_app: int
    ) -> DeploymentRecord:
        try:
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
                    enabled=new.enabled,
                    site_key=new.site_key,
                    allowed_origins=[],
                    anonymous_enabled=False,
                    connection_id=new.connection_id,
                    channel_settings=(
                        channel_settings_to_dict(new.channel_settings) if new.channel_settings is not None else {}
                    ),
                )
                session.add(dep)
                session.flush()
                return self._record(session, workspace_id, dep)
        except IntegrityError as error:
            if "uq_deployments_connection_id" in str(error.orig):
                raise ChannelConnectionInUseError from error
            raise

    def save_widget(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, data: WidgetSettingsInput
    ) -> DeploymentRecord:
        with self._sessions.begin() as session:
            dep = self._load_kind(session, workspace_id, deployment_id, DeploymentKind.WIDGET)
            dep.name = data.name
            dep.enabled = data.enabled
            dep.history_enabled = data.history_enabled
            dep.allowed_origins = list(data.allowed_origins)
            dep.anonymous_enabled = data.anonymous_enabled
            dep.jwt_issuer = data.jwt_issuer
            dep.jwt_audience = data.jwt_audience
            dep.jwks_url = data.jwks_url
            dep.appearance = appearance_to_dict(data.appearance)
            dep.updated_at = utcnow()
            session.flush()
            return self._record(session, workspace_id, dep)

    def save_standalone(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, name: str, data: StandaloneDeploymentInput
    ) -> DeploymentRecord:
        is_public = data.access_mode is StandaloneAccessMode.PUBLIC
        with self._sessions.begin() as session:
            dep = self._load_kind(session, workspace_id, deployment_id, DeploymentKind.STANDALONE)
            dep.name = name
            dep.enabled = data.enabled
            dep.anonymous_enabled = is_public
            dep.history_enabled = data.history_enabled
            dep.appearance = appearance_to_dict(data.appearance)
            dep.updated_at = utcnow()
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

    def save_channel(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, data: ChannelDeploymentInput
    ) -> DeploymentRecord:
        try:
            with self._sessions.begin() as session:
                dep = self._load_kind(session, workspace_id, deployment_id, DeploymentKind.CHANNEL)
                dep.name = data.name
                dep.enabled = data.enabled
                dep.history_enabled = data.history_enabled
                if data.connection_id is not None:
                    dep.connection_id = data.connection_id
                dep.channel_settings = channel_settings_to_dict(data.settings)
                dep.updated_at = utcnow()
                session.flush()
                return self._record(session, workspace_id, dep)
        except IntegrityError as error:
            if "uq_deployments_connection_id" in str(error.orig):
                raise ChannelConnectionInUseError from error
            raise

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
        channels = self._load_channels(session, workspace_id, [dep])
        return _deployment_record(dep, keys, channels.get(dep.connection_id))

    @staticmethod
    def _load_channels(
        session: Session, workspace_id: WorkspaceId, deployments: Sequence[Deployment]
    ) -> dict[UUID | None, str]:
        conn_ids = [d.connection_id for d in deployments if d.connection_id is not None]
        if not conn_ids:
            return {}
        rows = session.execute(
            select(ChannelConnection.id, ChannelConnection.channel).where(
                ChannelConnection.workspace_id == workspace_id,
                ChannelConnection.id.in_(conn_ids),
            )
        ).all()
        return dict(rows)

    def list_chat_pages(self, workspace_id: WorkspaceId) -> list[ChatPage]:
        statement = (
            select(App.name, Deployment.name, Deployment.code)
            .join(App, (App.id == Deployment.app_id) & (App.workspace_id == Deployment.workspace_id))
            .where(
                Deployment.workspace_id == workspace_id,
                Deployment.kind == DeploymentKind.STANDALONE,
                Deployment.enabled.is_(True),
                Deployment.anonymous_enabled.is_(False),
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
            return self._record(session, workspace_id, dep)

    def find_standalone_for_account(
        self,
        workspace_id: WorkspaceId,
        code: str,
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
            return PrivateStandaloneTarget(id=DeploymentId(dep.id), app_id=AppId(dep.app_id), access_mode=mode)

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
            existing.history_enabled = data.history_enabled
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


def rate_limit_values(saved: dict[str, int]) -> RateLimitValues:
    return RateLimitValues(**{name: int(saved[name]) for name in RATE_LIMIT_FIELDS if name in saved})
