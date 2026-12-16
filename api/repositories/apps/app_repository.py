"""SQL implementation of `AppStore`. Every statement filters by `workspace_id`."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.deployments import DeploymentKind
from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import App, Deployment, PromptVersion
from services.apps.contracts import (
    AppId,
    AppNameTakenError,
    AppNotFoundError,
    AppRecord,
    AppSettings,
    ModelChoice,
    StarterPrompt,
)

DEFAULT_WIDGET_NAME = "Web widget"


def _app_record(app: App, deployment: Deployment) -> AppRecord:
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
            jwt_issuer=deployment.jwt_issuer,
            jwt_audience=deployment.jwt_audience,
            jwks_url=deployment.jwks_url,
            history_enabled=deployment.history_enabled,
            show_tool_activity=app.show_tool_activity,
        ),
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
        starter: StarterPrompt | None = None,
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
                    jwt_issuer=settings.jwt_issuer,
                    jwt_audience=settings.jwt_audience,
                    jwks_url=settings.jwks_url,
                    history_enabled=settings.history_enabled,
                )
                session.add(deployment)
                if starter is not None:
                    _add_starter_prompt(session, workspace_id, app, starter)
                session.flush()
                record = _app_record(app, deployment)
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
            return [_app_record(app, primary_dep[app.id]) for app in apps if app.id in primary_dep]

    def get_app(self, workspace_id: WorkspaceId, app_id: AppId) -> AppRecord:
        with self._sessions() as session:
            app = self._load_app(session, workspace_id, app_id)
            deployment = self._load_primary_widget(session, workspace_id, app_id)
            return _app_record(app, deployment)

    def update_app(self, workspace_id: WorkspaceId, app_id: AppId, settings: AppSettings) -> AppRecord:
        now = utcnow()
        try:
            with self._sessions.begin() as session:
                app = self._load_app(session, workspace_id, app_id)
                deployment = self._load_primary_widget(session, workspace_id, app_id)
                app.name = settings.name
                app.show_tool_activity = settings.show_tool_activity
                app.model_provider = settings.model.provider
                app.model_name = settings.model.model
                app.updated_at = now
                deployment.allowed_origins = list(settings.allowed_origins)
                deployment.anonymous_enabled = settings.anonymous_enabled
                deployment.jwt_issuer = settings.jwt_issuer
                deployment.jwt_audience = settings.jwt_audience
                deployment.jwks_url = settings.jwks_url
                deployment.history_enabled = settings.history_enabled
                deployment.updated_at = now
                session.flush()
                return _app_record(app, deployment)
        except IntegrityError as error:
            raise AppNameTakenError from error

    def set_site_key(self, workspace_id: WorkspaceId, app_id: AppId, site_key: str) -> AppRecord:
        with self._sessions.begin() as session:
            app = self._load_app(session, workspace_id, app_id)
            deployment = self._load_primary_widget(session, workspace_id, app_id)
            deployment.site_key = site_key
            deployment.updated_at = utcnow()
            session.flush()
            return _app_record(app, deployment)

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


def _add_starter_prompt(session: Session, workspace_id: WorkspaceId, app: App, starter: StarterPrompt) -> None:
    """The new app's prompt, published as version 1 so the app can answer at once."""
    app.draft_prompt = starter.prompt
    app.published_version = 1
    session.add(
        PromptVersion(
            workspace_id=workspace_id,
            app_id=app.id,
            version=1,
            content=starter.prompt,
            published_by=starter.published_by,
        )
    )
