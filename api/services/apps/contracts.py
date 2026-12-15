"""Records, ports, and errors of the apps slice."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from libs.caller import AccountId, AppId, RoleId, WorkspaceId

# ---------- records ----------


@dataclass(frozen=True, slots=True)
class ModelChoice:
    """A provider plugin name and a model id. Both None means "not set here, inherit"."""

    provider: str | None = None
    model: str | None = None


@dataclass(frozen=True, slots=True)
class AppSettings:
    """Admin-editable settings of an app. Already validated and normalized by the service."""

    name: str
    allowed_origins: tuple[str, ...]
    model: ModelChoice
    anonymous_enabled: bool
    anonymous_role: str | None
    """Role name anonymous visitors get; None while anonymous access is off."""
    jwt_issuer: str | None
    jwt_audience: str | None
    jwks_url: str | None
    roles_claim: str
    history_enabled: bool = True
    show_tool_activity: bool = True
    """Whether the chat shows end users which tools an answer used."""


@dataclass(frozen=True, slots=True)
class StarterRole:
    """The role a new app starts with, its first prompt already published as version 1."""

    name: str
    prompt: str
    published_by: AccountId


@dataclass(frozen=True, slots=True)
class AppRecord:
    id: AppId
    app_code: str
    """Public identifier the widget uses."""
    site_key: str
    """Public key for anonymous visitors; rotate it to cut off old embeds."""
    settings: AppSettings
    created_at: datetime


@dataclass(frozen=True, slots=True)
class RoleRecord:
    id: RoleId
    app_id: AppId
    name: str
    model: ModelChoice
    published_version: int | None
    """None until the role's prompt is published for the first time."""


@dataclass(frozen=True, slots=True)
class PromptVersionRecord:
    version: int
    content: str
    published_at: datetime
    published_by: AccountId | None
    """None when the publishing admin was removed later."""


@dataclass(frozen=True, slots=True)
class PromptState:
    role: RoleRecord
    draft: str
    history: list[PromptVersionRecord]
    """Newest first. `history[0]` is the published version when one exists."""


# ---------- errors ----------


class AppsError(Exception):
    """Base error of the apps slice. `message` is safe to show to the admin."""

    message = "The request could not be completed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message


class AppNotFoundError(AppsError):
    message = "This app does not exist."


class RoleNotFoundError(AppsError):
    message = "This role does not exist in the app."


class PromptVersionNotFoundError(AppsError):
    message = "This prompt version does not exist."


class AppNameTakenError(AppsError):
    message = "An app with this name already exists."


class RoleNameTakenError(AppsError):
    message = "A role with this name already exists in the app."


class RoleInUseError(AppsError):
    message = "This role is the anonymous role of the app. Choose another anonymous role first."


class InvalidAppSettingsError(AppsError):
    message = "Some app settings are invalid."


class EmptyPromptError(AppsError):
    message = "The draft is empty; write a prompt before publishing."


class PromptConflictError(AppsError):
    message = "Someone else published this prompt at the same time. Reload and try again."


# ---------- ports ----------


class AppStore(Protocol):
    """Every operation is scoped by `workspace_id`; ids from another workspace behave as missing."""

    def create_app(
        self,
        workspace_id: WorkspaceId,
        settings: AppSettings,
        app_code: str,
        site_key: str,
        starter: StarterRole | None = None,
    ) -> AppRecord:
        """Creates the app and its first widget; with `starter`, also that role (no model of its own)
        and its prompt published as version 1, in the same transaction.

        Raises `AppNameTakenError` (unique per workspace); nothing is created on failure.
        """
        ...

    def list_apps(self, workspace_id: WorkspaceId) -> list[AppRecord]: ...

    def get_app(self, workspace_id: WorkspaceId, app_id: AppId) -> AppRecord:
        """Raises `AppNotFoundError`."""
        ...

    def update_app(self, workspace_id: WorkspaceId, app_id: AppId, settings: AppSettings) -> AppRecord:
        """Raises `AppNotFoundError` or `AppNameTakenError`."""
        ...

    def set_site_key(self, workspace_id: WorkspaceId, app_id: AppId, site_key: str) -> AppRecord: ...

    def list_roles(self, workspace_id: WorkspaceId, app_id: AppId) -> list[RoleRecord]: ...

    def add_role(self, workspace_id: WorkspaceId, app_id: AppId, name: str, model: ModelChoice) -> RoleRecord:
        """Raises `AppNotFoundError` or `RoleNameTakenError` (unique per app)."""
        ...

    def update_role_model(self, workspace_id: WorkspaceId, role_id: RoleId, model: ModelChoice) -> RoleRecord:
        """Raises `RoleNotFoundError`."""
        ...

    def delete_role(self, workspace_id: WorkspaceId, role_id: RoleId) -> None:
        """Deletes the role with its prompt history.

        Concurrency: `deployments.anonymous_role_id` (`ON DELETE RESTRICT`) prevents deleting a role
        that any deployment uses as its anonymous role, raised as `RoleInUseError`.
        Raises `RoleNotFoundError` or `RoleInUseError`.
        """
        ...

    def get_role(self, workspace_id: WorkspaceId, role_id: RoleId) -> RoleRecord:
        """Raises `RoleNotFoundError`."""
        ...


class PromptStore(Protocol):
    def get_draft(self, workspace_id: WorkspaceId, role_id: RoleId) -> str: ...

    def save_draft(self, workspace_id: WorkspaceId, role_id: RoleId, content: str) -> None: ...

    def history(self, workspace_id: WorkspaceId, role_id: RoleId) -> list[PromptVersionRecord]:
        """Newest first."""
        ...

    def get_version(self, workspace_id: WorkspaceId, role_id: RoleId, version: int) -> PromptVersionRecord:
        """Raises `PromptVersionNotFoundError`."""
        ...

    def publish(self, workspace_id: WorkspaceId, role_id: RoleId, content: str, by: AccountId | None) -> int:
        """Store `content` as the next version and point the role at it, in one transaction.

        Concurrency: the unique (role_id, version) constraint rejects a concurrent publish
        of the same number, raised as `PromptConflictError`.
        """
        ...
