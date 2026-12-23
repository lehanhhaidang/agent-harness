"""SQL implementation of `AppStore`. Every statement filters by `workspace_id`."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import App, PromptVersion
from repositories.quotas.quota_repository import require_room
from services.apps.contracts import (
    AppId,
    AppNameTakenError,
    AppNotFoundError,
    AppRecord,
    AppSettings,
    ModelChoice,
    StarterPrompt,
)


def _app_record(app: App) -> AppRecord:
    return AppRecord(
        id=AppId(app.id),
        created_at=app.created_at,
        settings=AppSettings(
            name=app.name,
            model=ModelChoice(provider=app.model_provider, model=app.model_name),
            show_tool_activity=app.show_tool_activity,
            memory_tokens=app.memory_tokens,
            summarize_history=app.summarize_history,
        ),
    )


class SqlAppStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def create_app(
        self,
        workspace_id: WorkspaceId,
        settings: AppSettings,
        starter: StarterPrompt | None = None,
    ) -> AppRecord:
        try:
            with self._sessions.begin() as session:
                require_room(session, workspace_id, agents=1)
                app = App(
                    workspace_id=workspace_id,
                    name=settings.name,
                    model_provider=settings.model.provider,
                    model_name=settings.model.model,
                    show_tool_activity=settings.show_tool_activity,
                    memory_tokens=settings.memory_tokens,
                    summarize_history=settings.summarize_history,
                )
                session.add(app)
                session.flush()
                if starter is not None:
                    _add_starter_prompt(session, workspace_id, app, starter)
                session.flush()
                record = _app_record(app)
        except IntegrityError as error:
            raise AppNameTakenError from error
        return record

    def list_apps(self, workspace_id: WorkspaceId) -> list[AppRecord]:
        statement = select(App).where(App.workspace_id == workspace_id, App.managed.is_(None)).order_by(App.created_at)
        with self._sessions() as session:
            return [_app_record(app) for app in session.scalars(statement)]

    def get_app(self, workspace_id: WorkspaceId, app_id: AppId) -> AppRecord:
        with self._sessions() as session:
            return _app_record(self._load_app(session, workspace_id, app_id))

    def update_app(self, workspace_id: WorkspaceId, app_id: AppId, settings: AppSettings) -> AppRecord:
        try:
            with self._sessions.begin() as session:
                app = self._load_app(session, workspace_id, app_id)
                app.name = settings.name
                app.show_tool_activity = settings.show_tool_activity
                app.memory_tokens = settings.memory_tokens
                app.summarize_history = settings.summarize_history
                app.model_provider = settings.model.provider
                app.model_name = settings.model.model
                app.updated_at = utcnow()
                session.flush()
                return _app_record(app)
        except IntegrityError as error:
            raise AppNameTakenError from error

    @staticmethod
    def _load_app(session: Session, workspace_id: WorkspaceId, app_id: AppId) -> App:
        app = session.scalar(select(App).where(App.workspace_id == workspace_id, App.id == app_id))
        if app is None:
            raise AppNotFoundError
        return app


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
