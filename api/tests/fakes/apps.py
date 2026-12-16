"""In-memory fakes of the apps ports."""

from dataclasses import replace
from uuid import uuid4

from libs.caller import AccountId, WorkspaceId
from services.apps.contracts import (
    AppId,
    AppNameTakenError,
    AppNotFoundError,
    AppRecord,
    AppSettings,
    PromptVersionNotFoundError,
    PromptVersionRecord,
    StarterPrompt,
)
from tests.fakes.accounts import FIXED_NOW


class InMemoryApps:
    """Implements `AppStore` and `PromptStore`."""

    def __init__(self) -> None:
        self.apps: dict[AppId, tuple[WorkspaceId, AppRecord]] = {}
        self.drafts: dict[AppId, str] = {}
        self.versions: dict[AppId, list[PromptVersionRecord]] = {}

    # AppStore
    def create_app(
        self,
        workspace_id: WorkspaceId,
        settings: AppSettings,
        app_code: str,
        site_key: str,
        starter: StarterPrompt | None = None,
    ) -> AppRecord:
        if any(ws == workspace_id and app.settings.name == settings.name for ws, app in self.apps.values()):
            raise AppNameTakenError
        record = AppRecord(
            id=AppId(uuid4()), app_code=app_code, site_key=site_key, settings=settings, created_at=FIXED_NOW
        )
        self.apps[record.id] = (workspace_id, record)
        if starter is not None:
            self.save_draft(workspace_id, record.id, starter.prompt)
            self.publish(workspace_id, record.id, starter.prompt, by=starter.published_by)
        return record

    def list_apps(self, workspace_id: WorkspaceId) -> list[AppRecord]:
        return [app for ws, app in self.apps.values() if ws == workspace_id]

    def get_app(self, workspace_id: WorkspaceId, app_id: AppId) -> AppRecord:
        ws, app = self.apps.get(app_id, (None, None))
        if app is None or ws != workspace_id:
            raise AppNotFoundError
        return app

    def update_app(self, workspace_id: WorkspaceId, app_id: AppId, settings: AppSettings) -> AppRecord:
        app = replace(self.get_app(workspace_id, app_id), settings=settings)
        self.apps[app_id] = (workspace_id, app)
        return app

    def set_site_key(self, workspace_id: WorkspaceId, app_id: AppId, site_key: str) -> AppRecord:
        app = replace(self.get_app(workspace_id, app_id), site_key=site_key)
        self.apps[app_id] = (workspace_id, app)
        return app

    # PromptStore
    def get_draft(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[str, int | None]:
        self.get_app(workspace_id, app_id)
        versions = self.versions.get(app_id, [])
        return self.drafts.get(app_id, ""), len(versions) or None

    def save_draft(self, workspace_id: WorkspaceId, app_id: AppId, content: str) -> None:
        self.get_app(workspace_id, app_id)
        self.drafts[app_id] = content

    def history(self, workspace_id: WorkspaceId, app_id: AppId) -> list[PromptVersionRecord]:
        self.get_app(workspace_id, app_id)
        return sorted(self.versions.get(app_id, []), key=lambda v: v.version, reverse=True)

    def get_version(self, workspace_id: WorkspaceId, app_id: AppId, version: int) -> PromptVersionRecord:
        match = [v for v in self.history(workspace_id, app_id) if v.version == version]
        if not match:
            raise PromptVersionNotFoundError
        return match[0]

    def publish(self, workspace_id: WorkspaceId, app_id: AppId, content: str, by: AccountId | None) -> int:
        self.get_app(workspace_id, app_id)
        version = len(self.versions.get(app_id, [])) + 1
        record = PromptVersionRecord(version=version, content=content, published_at=FIXED_NOW, published_by=by)
        self.versions.setdefault(app_id, []).append(record)
        return version
