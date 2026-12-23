"""App and prompt use cases. Every admin (owner or admin) may manage apps."""

from dataclasses import dataclass, field
from typing import Protocol

from domain.prompts.template import PromptTooLongError, check_prompt
from libs.caller import AdminCaller, WorkspaceId
from services.apps.contracts import (
    MAX_MEMORY_TOKENS,
    MIN_MEMORY_TOKENS,
    SUGGESTED_MEMORY_TOKENS,
    AppId,
    AppRecord,
    AppSettings,
    AppStore,
    EmptyPromptError,
    InvalidAppSettingsError,
    ModelChoice,
    PromptState,
    PromptStore,
    StarterPrompt,
)
from services.apps.validation import check_model
from services.providers.contracts import ModelPluginCatalog


@dataclass(frozen=True, slots=True)
class AppSettingsInput:
    """Settings as submitted; the service validates and normalizes them."""

    name: str
    model: ModelChoice = field(default_factory=ModelChoice)
    show_tool_activity: bool = True
    memory_tokens: int = SUGGESTED_MEMORY_TOKENS
    summarize_history: bool = True


class WorkspaceProviders(Protocol):
    def configured_providers(self, workspace_id: WorkspaceId) -> set[str]:
        """Providers the workspace set up, its custom ones included."""
        ...

    def require_model(self, workspace_id: WorkspaceId, provider: str | None, model: str | None) -> None:
        """Raises `ModelNotAvailableError` for a model of the managed provider that is not lent."""
        ...


@dataclass(frozen=True, slots=True)
class AppService:
    """Invariant: model choices name an installed provider plugin or a custom provider of the workspace."""

    apps: AppStore
    catalog: ModelPluginCatalog
    providers: WorkspaceProviders

    def create(self, caller: AdminCaller, data: AppSettingsInput, starter_prompt: str | None = None) -> AppRecord:
        """The app starts with no deployment; the admin adds widgets, chat pages, or API access later.

        With a non-blank `starter_prompt` the app starts with that prompt published as version 1, so the
        admin can chat right away (spec UI-01, smart defaults). Raises `InvalidAppSettingsError` for a
        prompt that is too long.
        """
        settings = self._settings(caller, data)
        starter = None
        if starter_prompt is not None and starter_prompt.strip():
            _check(starter_prompt)
            starter = StarterPrompt(prompt=starter_prompt, published_by=caller.account_id)
        return self.apps.create_app(caller.workspace_id, settings, starter=starter)

    def list_apps(self, caller: AdminCaller) -> list[AppRecord]:
        return self.apps.list_apps(caller.workspace_id)

    def get(self, caller: AdminCaller, app_id: AppId) -> AppRecord:
        return self.apps.get_app(caller.workspace_id, app_id)

    def update(self, caller: AdminCaller, app_id: AppId, data: AppSettingsInput) -> AppRecord:
        return self.apps.update_app(caller.workspace_id, app_id, self._settings(caller, data))

    def _settings(self, caller: AdminCaller, data: AppSettingsInput) -> AppSettings:
        name = data.name.strip()
        if not name:
            raise InvalidAppSettingsError("The app needs a name.")
        if not MIN_MEMORY_TOKENS <= data.memory_tokens <= MAX_MEMORY_TOKENS:
            raise InvalidAppSettingsError(
                f"Conversation memory must be between {MIN_MEMORY_TOKENS} and {MAX_MEMORY_TOKENS} tokens."
            )
        model = check_model(self.catalog, data.model, self.providers.configured_providers(caller.workspace_id))
        self.providers.require_model(caller.workspace_id, model.provider, model.model)
        return AppSettings(
            name=name,
            model=model,
            show_tool_activity=data.show_tool_activity,
            memory_tokens=data.memory_tokens,
            summarize_history=data.summarize_history,
        )


@dataclass(frozen=True, slots=True)
class PromptService:
    """Draft, publish, history, and rollback of an app's prompt.

    Invariants:
    - Published versions are immutable and numbered without gaps; end users only ever get a published version.
    - Rollback copies an old version into the draft; it never changes what is published.
    """

    prompts: PromptStore

    def state(self, caller: AdminCaller, app_id: AppId) -> PromptState:
        draft, published = self.prompts.get_draft(caller.workspace_id, app_id)
        return PromptState(
            app_id=app_id,
            draft=draft,
            published_version=published,
            history=self.prompts.history(caller.workspace_id, app_id),
        )

    def save_draft(self, caller: AdminCaller, app_id: AppId, content: str) -> PromptState:
        self.prompts.get_draft(caller.workspace_id, app_id)
        _check(content)
        self.prompts.save_draft(caller.workspace_id, app_id, content)
        return self.state(caller, app_id)

    def publish(self, caller: AdminCaller, app_id: AppId) -> PromptState:
        """Raises `EmptyPromptError` for a blank draft and `PromptConflictError` on a concurrent publish."""
        draft, _ = self.prompts.get_draft(caller.workspace_id, app_id)
        if not draft.strip():
            raise EmptyPromptError
        self.prompts.publish(caller.workspace_id, app_id, draft, by=caller.account_id)
        return self.state(caller, app_id)

    def rollback(self, caller: AdminCaller, app_id: AppId, version: int) -> PromptState:
        """Copy `version` into the draft. Raises `PromptVersionNotFoundError`."""
        self.prompts.get_draft(caller.workspace_id, app_id)
        old = self.prompts.get_version(caller.workspace_id, app_id, version)
        self.prompts.save_draft(caller.workspace_id, app_id, old.content)
        return self.state(caller, app_id)


def _check(content: str) -> None:
    try:
        check_prompt(content)
    except PromptTooLongError as error:
        raise InvalidAppSettingsError("The prompt is too long.") from error
