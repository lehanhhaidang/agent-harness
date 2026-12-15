"""SQL implementation of `AppStore`. Every statement filters by `workspace_id`."""

from typing import Any, cast
from uuid import UUID

from sqlalchemy import CursorResult, delete, exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.deployments import DeploymentKind
from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import App, AppRole, Deployment, PromptVersion
from services.apps.contracts import (
    AppId,
    AppNameTakenError,
    AppNotFoundError,
    AppRecord,
    AppSettings,
    InvalidAppSettingsError,
    ModelChoice,
    RoleId,
    RoleInUseError,
    RoleNameTakenError,
    RoleNotFoundError,
    RoleRecord,
    StarterRole,
)

DEFAULT_WIDGET_NAME = "Web widget"


def _app_record(app: App, deployment: Deployment, anonymous_role: str | None) -> AppRecord:
    return AppRecord(
        id=AppId(app.id),
        app_code=deployment.code,
        site_key=deployment.site_key or "",
        created_at=app.created_at,
        settings=AppSettings(
            name=app.name,
            allowed_origins=tuple(deployment.allowed_origins),
            model=ModelChoice(provider=app.model_provider, model=app.model_name),
            anonymous_enabled=deployment.anonymous_enabled,
            anonymous_role=anonymous_role if deployment.anonymous_enabled else None,
            jwt_issuer=deployment.jwt_issuer,
            jwt_audience=deployment.jwt_audience,
            jwks_url=deployment.jwks_url,
            roles_claim=deployment.roles_claim,
            history_enabled=deployment.history_enabled,
            show_tool_activity=app.show_tool_activity,
        ),
    )


def _role_record(role: AppRole) -> RoleRecord:
    return RoleRecord(
        id=RoleId(role.id),
        app_id=AppId(role.app_id),
        name=role.name,
        model=ModelChoice(provider=role.model_provider, model=role.model_name),
        published_version=role.published_version,
    )


class SqlAppStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def create_app(
        self,
        workspace_id: WorkspaceId,
        settings: AppSettings,
        app_code: str,
        site_key: str,
        starter: StarterRole | None = None,
    ) -> AppRecord:
        try:
            with self._sessions.begin() as session:
                app = App(
                    workspace_id=workspace_id,
                    name=settings.name,
                    model_provider=settings.model.provider,
                    model_name=settings.model.model,
                    show_tool_activity=settings.show_tool_activity,
                )
                session.add(app)
                session.flush()
                deployment = Deployment(
                    workspace_id=workspace_id,
                    app_id=app.id,
                    kind=DeploymentKind.WIDGET,
                    name=DEFAULT_WIDGET_NAME,
                    code=app_code,
                    enabled=True,
                    site_key=site_key,
                    allowed_origins=list(settings.allowed_origins),
                    anonymous_enabled=False,
                    anonymous_role_id=None,
                    jwt_issuer=settings.jwt_issuer,
                    jwt_audience=settings.jwt_audience,
                    jwks_url=settings.jwks_url,
                    roles_claim=settings.roles_claim,
                    history_enabled=settings.history_enabled,
                )
                session.add(deployment)
                if starter is not None:
                    _add_starter_role(session, workspace_id, app.id, starter)
                session.flush()
                record = _app_record(app, deployment, None)
        except IntegrityError as error:
            raise AppNameTakenError from error
        return record

    def list_apps(self, workspace_id: WorkspaceId) -> list[AppRecord]:
        apps_stmt = select(App).where(App.workspace_id == workspace_id, App.managed.is_(None)).order_by(App.created_at)
        deps_stmt = (
            select(Deployment)
            .where(Deployment.workspace_id == workspace_id, Deployment.kind == DeploymentKind.WIDGET)
            .order_by(Deployment.created_at)
        )
        with self._sessions() as session:
            apps = list(session.scalars(apps_stmt))
            if not apps:
                return []
            primary_dep: dict[UUID, Deployment] = {}
            for dep in session.scalars(deps_stmt):
                primary_dep.setdefault(dep.app_id, dep)
            role_ids = {dep.anonymous_role_id for dep in primary_dep.values() if dep.anonymous_role_id is not None}
            role_names: dict[UUID, str] = {}
            if role_ids:
                rows = session.execute(
                    select(AppRole.id, AppRole.name).where(
                        AppRole.workspace_id == workspace_id, AppRole.id.in_(role_ids)
                    )
                ).all()
                role_names = {row.id: row.name for row in rows}
            return [
                _app_record(
                    app,
                    primary_dep[app.id],
                    role_names.get(primary_dep[app.id].anonymous_role_id)  # type: ignore[arg-type]
                    if primary_dep[app.id].anonymous_role_id
                    else None,
                )
                for app in apps
                if app.id in primary_dep
            ]

    def get_app(self, workspace_id: WorkspaceId, app_id: AppId) -> AppRecord:
        with self._sessions() as session:
            app = self._load_app(session, workspace_id, app_id)
            deployment = self._load_primary_widget(session, workspace_id, app_id)
            anonymous_role = (
                session.scalar(
                    select(AppRole.name).where(
                        AppRole.workspace_id == workspace_id,
                        AppRole.app_id == app_id,
                        AppRole.id == deployment.anonymous_role_id,
                    )
                )
                if deployment.anonymous_role_id
                else None
            )
            return _app_record(app, deployment, anonymous_role)

    def update_app(self, workspace_id: WorkspaceId, app_id: AppId, settings: AppSettings) -> AppRecord:
        now = utcnow()
        try:
            with self._sessions.begin() as session:
                app = self._load_app(session, workspace_id, app_id)
                deployment = self._load_primary_widget(session, workspace_id, app_id)
                role_id = self._resolve_role_id(session, workspace_id, app_id, settings.anonymous_role)
                app.name = settings.name
                app.show_tool_activity = settings.show_tool_activity
                app.model_provider = settings.model.provider
                app.model_name = settings.model.model
                app.updated_at = now
                deployment.allowed_origins = list(settings.allowed_origins)
                deployment.anonymous_enabled = settings.anonymous_enabled
                deployment.anonymous_role_id = role_id if settings.anonymous_enabled else None
                deployment.jwt_issuer = settings.jwt_issuer
                deployment.jwt_audience = settings.jwt_audience
                deployment.jwks_url = settings.jwks_url
                deployment.roles_claim = settings.roles_claim
                deployment.history_enabled = settings.history_enabled
                deployment.updated_at = now
                session.flush()
                return _app_record(app, deployment, settings.anonymous_role if settings.anonymous_enabled else None)
        except IntegrityError as error:
            raise AppNameTakenError from error

    def set_site_key(self, workspace_id: WorkspaceId, app_id: AppId, site_key: str) -> AppRecord:
        with self._sessions.begin() as session:
            app = self._load_app(session, workspace_id, app_id)
            deployment = self._load_primary_widget(session, workspace_id, app_id)
            deployment.site_key = site_key
            deployment.updated_at = utcnow()
            session.flush()
            anonymous_role = (
                session.scalar(
                    select(AppRole.name).where(
                        AppRole.workspace_id == workspace_id,
                        AppRole.app_id == app_id,
                        AppRole.id == deployment.anonymous_role_id,
                    )
                )
                if deployment.anonymous_role_id
                else None
            )
            return _app_record(app, deployment, anonymous_role)

    def list_roles(self, workspace_id: WorkspaceId, app_id: AppId) -> list[RoleRecord]:
        statement = (
            select(AppRole)
            .where(AppRole.workspace_id == workspace_id, AppRole.app_id == app_id)
            .order_by(AppRole.created_at)
        )
        with self._sessions() as session:
            return [_role_record(role) for role in session.scalars(statement)]

    def add_role(self, workspace_id: WorkspaceId, app_id: AppId, name: str, model: ModelChoice) -> RoleRecord:
        try:
            with self._sessions.begin() as session:
                self._load_app(session, workspace_id, app_id)
                role = AppRole(
                    workspace_id=workspace_id,
                    app_id=app_id,
                    name=name,
                    model_provider=model.provider,
                    model_name=model.model,
                )
                session.add(role)
                session.flush()
                record = _role_record(role)
        except IntegrityError as error:
            raise RoleNameTakenError from error
        return record

    def update_role_model(self, workspace_id: WorkspaceId, role_id: RoleId, model: ModelChoice) -> RoleRecord:
        with self._sessions.begin() as session:
            role = self._load_role(session, workspace_id, role_id)
            role.model_provider, role.model_name = model.provider, model.model
            role.updated_at = utcnow()
            session.flush()
            return _role_record(role)

    def delete_role(self, workspace_id: WorkspaceId, role_id: RoleId) -> None:
        in_use = select(
            exists().where(Deployment.workspace_id == workspace_id, Deployment.anonymous_role_id == role_id)
        )
        try:
            with self._sessions.begin() as session:
                if bool(session.scalar(in_use)):
                    raise RoleInUseError
                statement = delete(AppRole).where(AppRole.workspace_id == workspace_id, AppRole.id == role_id)
                if cast(CursorResult[Any], session.execute(statement)).rowcount == 0:
                    raise RoleNotFoundError
        except IntegrityError as error:
            raise RoleInUseError from error

    def get_role(self, workspace_id: WorkspaceId, role_id: RoleId) -> RoleRecord:
        with self._sessions() as session:
            return _role_record(self._load_role(session, workspace_id, role_id))

    @staticmethod
    def _resolve_role_id(
        session: Session, workspace_id: WorkspaceId, app_id: AppId, role_name: str | None
    ) -> UUID | None:
        if role_name is None:
            return None
        role_id = session.scalar(
            select(AppRole.id).where(
                AppRole.workspace_id == workspace_id, AppRole.app_id == app_id, AppRole.name == role_name
            )
        )
        if role_id is None:
            raise InvalidAppSettingsError("Anonymous access needs an existing role of this app.")
        return role_id

    @staticmethod
    def _load_app(session: Session, workspace_id: WorkspaceId, app_id: AppId) -> App:
        app = session.scalar(select(App).where(App.workspace_id == workspace_id, App.id == app_id))
        if app is None:
            raise AppNotFoundError
        return app

    @staticmethod
    def _load_primary_widget(session: Session, workspace_id: WorkspaceId, app_id: AppId) -> Deployment:
        statement = (
            select(Deployment)
            .where(
                Deployment.workspace_id == workspace_id,
                Deployment.app_id == app_id,
                Deployment.kind == DeploymentKind.WIDGET,
            )
            .order_by(Deployment.created_at)
        )
        deployment = session.scalars(statement).first()
        if deployment is None:
            raise AppNotFoundError
        return deployment

    @staticmethod
    def _load_role(session: Session, workspace_id: WorkspaceId, role_id: RoleId) -> AppRole:
        role = session.scalar(select(AppRole).where(AppRole.workspace_id == workspace_id, AppRole.id == role_id))
        if role is None:
            raise RoleNotFoundError
        return role


def _add_starter_role(session: Session, workspace_id: WorkspaceId, app_id: UUID, starter: StarterRole) -> None:
    """The new app's first role, its prompt published as version 1 so the app can answer at once."""
    role = AppRole(
        workspace_id=workspace_id,
        app_id=app_id,
        name=starter.name,
        draft_prompt=starter.prompt,
        published_version=1,
    )
    session.add(role)
    session.flush()
    session.add(
        PromptVersion(
            workspace_id=workspace_id,
            role_id=role.id,
            version=1,
            content=starter.prompt,
            published_by=starter.published_by,
        )
    )
