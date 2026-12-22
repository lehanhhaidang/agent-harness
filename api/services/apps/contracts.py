"""Records, ports, and errors of the apps slice."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from libs.caller import AccountId, AppId, WorkspaceId

# ---------- records ----------


@dataclass(frozen=True, slots=True)
class ModelChoice:
    """A provider plugin name and a model id. Both None means "not set here, inherit"."""

    provider: str | None = None
    model: str | None = None


SUGGESTED_MEMORY_TOKENS = 32_000
MIN_MEMORY_TOKENS = 1_000
MAX_MEMORY_TOKENS = 500_000


@dataclass(frozen=True, slots=True)
class AppSettings:
    """Admin-editable settings of an app. Already validated and normalized by the service."""

    name: str
    model: ModelChoice
    show_tool_activity: bool = True
    """Whether the chat shows end users which tools an answer used."""
    memory_tokens: int = SUGGESTED_MEMORY_TOKENS
    """The most tokens of earlier conversation one prompt carries."""
    summarize_history: bool = True
    """Whether the older part of a long conversation is summarized instead of only left out."""


@dataclass(frozen=True, slots=True)
class StarterPrompt:
    """The prompt a new app starts with, already published as version 1."""

    prompt: str
    published_by: AccountId


@dataclass(frozen=True, slots=True)
class AppRecord:
    id: AppId
    settings: AppSettings
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PromptVersionRecord:
    version: int
    content: str
    published_at: datetime
    published_by: AccountId | None
    """None when the publishing admin was removed later."""


@dataclass(frozen=True, slots=True)
class PromptState:
    app_id: AppId
    draft: str
    published_version: int | None
    """None until the prompt is published for the first time."""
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


class PromptVersionNotFoundError(AppsError):
    message = "This prompt version does not exist."


class AppNameTakenError(AppsError):
    message = "An app with this name already exists."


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
        starter: StarterPrompt | None = None,
    ) -> AppRecord:
        """Creates the app, with no deployment; with `starter`, its prompt published as version 1, in the
        same transaction.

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


class PromptStore(Protocol):
    """Every operation is scoped by `workspace_id`; an app of another workspace raises `AppNotFoundError`."""

    def get_draft(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[str, int | None]:
        """The draft and the published version number. Raises `AppNotFoundError`."""
        ...

    def save_draft(self, workspace_id: WorkspaceId, app_id: AppId, content: str) -> None: ...

    def history(self, workspace_id: WorkspaceId, app_id: AppId) -> list[PromptVersionRecord]:
        """Newest first."""
        ...

    def get_version(self, workspace_id: WorkspaceId, app_id: AppId, version: int) -> PromptVersionRecord:
        """Raises `PromptVersionNotFoundError`."""
        ...

    def publish(self, workspace_id: WorkspaceId, app_id: AppId, content: str, by: AccountId | None) -> int:
        """Store `content` as the next version and point the app at it, in one transaction.

        Concurrency: the unique (app_id, version) constraint rejects a concurrent publish
        of the same number, raised as `PromptConflictError`.
        """
        ...
