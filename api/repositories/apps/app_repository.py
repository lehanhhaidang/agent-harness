"""SQL implementation of `AppStore`. Every statement filters by `workspace_id`."""

from typing import Any, cast

from sqlalchemy import CursorResult, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import App, AppRole
from services.apps.contracts import (
    AppId,
    AppNameTakenError,
    AppNotFoundError,
    AppRecord,
    AppSettings,
    ModelChoice,
    RoleId,
    RoleNameTakenError,
    RoleNotFoundError,
    RoleRecord,
)


def _settings_columns(settings: AppSettings) -> dict[str, Any]:
    return {
        "name": settings.name,
        "allowed_origins": list(settings.allowed_origins),
        "model_provider": settings.model.provider,
        "model_name": settings.model.model,
        "anonymous_enabled": settings.anonymous_enabled,
        "anonymous_role": settings.anonymous_role,
        "jwt_issuer": settings.jwt_issuer,
        "jwt_audience": settings.jwt_audience,
        "jwks_url": settings.jwks_url,
        "roles_claim": settings.roles_claim,
    }


def _app_record(app: App) -> AppRecord:
    return AppRecord(
        id=AppId(app.id),
        app_code=app.app_code,
        site_key=app.site_key,
        created_at=app.created_at,
        settings=AppSettings(
            name=app.name,
            allowed_origins=tuple(app.allowed_origins),
            model=ModelChoice(provider=app.model_provider, model=app.model_name),
            anonymous_enabled=app.anonymous_enabled,
            anonymous_role=app.anonymous_role,
            jwt_issuer=app.jwt_issuer,
            jwt_audience=app.jwt_audience,
            jwks_url=app.jwks_url,
            roles_claim=app.roles_claim,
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

    def create_app(self, workspace_id: WorkspaceId, settings: AppSettings, app_code: str, site_key: str) -> AppRecord:
        try:
            with self._sessions.begin() as session:
                app = App(
                    workspace_id=workspace_id, app_code=app_code, site_key=site_key, **_settings_columns(settings)
                )
                session.add(app)
                session.flush()
                record = _app_record(app)
        except IntegrityError as error:
            raise AppNameTakenError from error
        return record

    def list_apps(self, workspace_id: WorkspaceId) -> list[AppRecord]:
        statement = select(App).where(App.workspace_id == workspace_id).order_by(App.created_at)
        with self._sessions() as session:
            return [_app_record(app) for app in session.scalars(statement)]

    def get_app(self, workspace_id: WorkspaceId, app_id: AppId) -> AppRecord:
        with self._sessions() as session:
            return _app_record(self._load_app(session, workspace_id, app_id))

    def update_app(self, workspace_id: WorkspaceId, app_id: AppId, settings: AppSettings) -> AppRecord:
        return self._update_app(workspace_id, app_id, _settings_columns(settings))

    def set_site_key(self, workspace_id: WorkspaceId, app_id: AppId, site_key: str) -> AppRecord:
        return self._update_app(workspace_id, app_id, {"site_key": site_key})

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
        with self._sessions.begin() as session:
            statement = delete(AppRole).where(AppRole.workspace_id == workspace_id, AppRole.id == role_id)
            if cast(CursorResult[Any], session.execute(statement)).rowcount == 0:
                raise RoleNotFoundError

    def get_role(self, workspace_id: WorkspaceId, role_id: RoleId) -> RoleRecord:
        with self._sessions() as session:
            return _role_record(self._load_role(session, workspace_id, role_id))

    def _update_app(self, workspace_id: WorkspaceId, app_id: AppId, values: dict[str, Any]) -> AppRecord:
        statement = (
            update(App).where(App.workspace_id == workspace_id, App.id == app_id).values(**values, updated_at=utcnow())
        )
        try:
            with self._sessions.begin() as session:
                if cast(CursorResult[Any], session.execute(statement)).rowcount == 0:
                    raise AppNotFoundError
        except IntegrityError as error:
            raise AppNameTakenError from error
        return self.get_app(workspace_id, app_id)

    @staticmethod
    def _load_app(session: Session, workspace_id: WorkspaceId, app_id: AppId) -> App:
        app = session.scalar(select(App).where(App.workspace_id == workspace_id, App.id == app_id))
        if app is None:
            raise AppNotFoundError
        return app

    @staticmethod
    def _load_role(session: Session, workspace_id: WorkspaceId, role_id: RoleId) -> AppRole:
        role = session.scalar(select(AppRole).where(AppRole.workspace_id == workspace_id, AppRole.id == role_id))
        if role is None:
            raise RoleNotFoundError
        return role
