"""In-memory fakes of the apps ports."""

from dataclasses import dataclass, replace
from uuid import uuid4

from libs.caller import AccountId, WorkspaceId
from services.apps.contracts import (
    AppId,
    AppNameTakenError,
    AppNotFoundError,
    AppRecord,
    AppSettings,
    ModelChoice,
    PromptVersionNotFoundError,
    PromptVersionRecord,
    RoleId,
    RoleNameTakenError,
    RoleNotFoundError,
    RoleRecord,
    StarterRole,
)
from tests.fakes.accounts import FIXED_NOW


@dataclass
class _Role:
    workspace_id: WorkspaceId
    record: RoleRecord
    draft: str = ""


class InMemoryApps:
    """Implements `AppStore` and `PromptStore`."""

    def __init__(self) -> None:
        self.apps: dict[AppId, tuple[WorkspaceId, AppRecord]] = {}
        self.roles: dict[RoleId, _Role] = {}
        self.versions: dict[RoleId, list[PromptVersionRecord]] = {}

    # AppStore
    def create_app(
        self,
        workspace_id: WorkspaceId,
        settings: AppSettings,
        app_code: str,
        site_key: str,
        starter: StarterRole | None = None,
    ) -> AppRecord:
        if any(ws == workspace_id and app.settings.name == settings.name for ws, app in self.apps.values()):
            raise AppNameTakenError
        record = AppRecord(
            id=AppId(uuid4()), app_code=app_code, site_key=site_key, settings=settings, created_at=FIXED_NOW
        )
        self.apps[record.id] = (workspace_id, record)
        if starter is not None:
            role = self.add_role(workspace_id, record.id, starter.name, ModelChoice())
            self.save_draft(workspace_id, role.id, starter.prompt)
            self.publish(workspace_id, role.id, starter.prompt, by=starter.published_by)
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

    def list_roles(self, workspace_id: WorkspaceId, app_id: AppId) -> list[RoleRecord]:
        return [r.record for r in self.roles.values() if r.workspace_id == workspace_id and r.record.app_id == app_id]

    def add_role(self, workspace_id: WorkspaceId, app_id: AppId, name: str, model: ModelChoice) -> RoleRecord:
        self.get_app(workspace_id, app_id)
        if any(r.name == name for r in self.list_roles(workspace_id, app_id)):
            raise RoleNameTakenError
        record = RoleRecord(id=RoleId(uuid4()), app_id=app_id, name=name, model=model, published_version=None)
        self.roles[record.id] = _Role(workspace_id=workspace_id, record=record)
        return record

    def update_role_model(self, workspace_id: WorkspaceId, role_id: RoleId, model: ModelChoice) -> RoleRecord:
        role = self._role(workspace_id, role_id)
        role.record = replace(role.record, model=model)
        return role.record

    def delete_role(self, workspace_id: WorkspaceId, role_id: RoleId) -> None:
        self._role(workspace_id, role_id)
        del self.roles[role_id]
        self.versions.pop(role_id, None)

    def get_role(self, workspace_id: WorkspaceId, role_id: RoleId) -> RoleRecord:
        return self._role(workspace_id, role_id).record

    # PromptStore
    def get_draft(self, workspace_id: WorkspaceId, role_id: RoleId) -> str:
        return self._role(workspace_id, role_id).draft

    def save_draft(self, workspace_id: WorkspaceId, role_id: RoleId, content: str) -> None:
        self._role(workspace_id, role_id).draft = content

    def history(self, workspace_id: WorkspaceId, role_id: RoleId) -> list[PromptVersionRecord]:
        self._role(workspace_id, role_id)
        return sorted(self.versions.get(role_id, []), key=lambda v: v.version, reverse=True)

    def get_version(self, workspace_id: WorkspaceId, role_id: RoleId, version: int) -> PromptVersionRecord:
        match = [v for v in self.history(workspace_id, role_id) if v.version == version]
        if not match:
            raise PromptVersionNotFoundError
        return match[0]

    def publish(self, workspace_id: WorkspaceId, role_id: RoleId, content: str, by: AccountId | None) -> int:
        role = self._role(workspace_id, role_id)
        version = len(self.versions.get(role_id, [])) + 1
        record = PromptVersionRecord(version=version, content=content, published_at=FIXED_NOW, published_by=by)
        self.versions.setdefault(role_id, []).append(record)
        role.record = replace(role.record, published_version=version)
        return version

    def _role(self, workspace_id: WorkspaceId, role_id: RoleId) -> _Role:
        role = self.roles.get(role_id)
        if role is None or role.workspace_id != workspace_id:
            raise RoleNotFoundError
        return role
