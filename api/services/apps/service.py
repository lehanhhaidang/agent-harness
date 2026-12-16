"""App and prompt use cases. Every admin (owner or admin) may manage apps."""

import secrets
from collections.abc import Callable
from dataclasses import dataclass, field

from domain.prompts.template import PromptTooLongError, check_prompt
from libs.caller import AdminCaller
from services.apps.contracts import (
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
from services.apps.validation import check_model, normalize_origins, optional_text
from services.providers.contracts import ModelPluginCatalog

APP_CODE_BYTES = 9
SITE_KEY_BYTES = 24
SITE_KEY_PREFIX = "pk_"


@dataclass(frozen=True, slots=True)
class AppSettingsInput:
    """Settings as submitted; the service validates and normalizes them."""

    name: str
    allowed_origins: list[str] = field(default_factory=list)
    model: ModelChoice = field(default_factory=ModelChoice)
    anonymous_enabled: bool = False
    jwt_issuer: str | None = None
    jwt_audience: str | None = None
    jwks_url: str | None = None
    history_enabled: bool = True
    show_tool_activity: bool = True


@dataclass(frozen=True, slots=True)
class AppService:
    """Invariant: model choices name an installed provider plugin."""

    apps: AppStore
    catalog: ModelPluginCatalog
    new_token: Callable[[int], str] = secrets.token_urlsafe

    def create(self, caller: AdminCaller, data: AppSettingsInput, starter_prompt: str | None = None) -> AppRecord:
        """Anonymous access starts off.

        With a non-blank `starter_prompt` the app starts with that prompt published as version 1, so the
        admin can chat right away (spec UI-01, smart defaults). Raises `InvalidAppSettingsError` for a
        prompt that is too long.
        """
        settings = self._settings(data)
        starter = None
        if starter_prompt is not None and starter_prompt.strip():
            _check(starter_prompt)
            starter = StarterPrompt(prompt=starter_prompt, published_by=caller.account_id)
        return self.apps.create_app(
            caller.workspace_id,
            settings,
            app_code=self.new_token(APP_CODE_BYTES),
            site_key=SITE_KEY_PREFIX + self.new_token(SITE_KEY_BYTES),
            starter=starter,
        )

    def list_apps(self, caller: AdminCaller) -> list[AppRecord]:
        return self.apps.list_apps(caller.workspace_id)

    def get(self, caller: AdminCaller, app_id: AppId) -> AppRecord:
        return self.apps.get_app(caller.workspace_id, app_id)

    def update(self, caller: AdminCaller, app_id: AppId, data: AppSettingsInput) -> AppRecord:
        return self.apps.update_app(caller.workspace_id, app_id, self._settings(data))

    def rotate_site_key(self, caller: AdminCaller, app_id: AppId) -> AppRecord:
        return self.apps.set_site_key(caller.workspace_id, app_id, SITE_KEY_PREFIX + self.new_token(SITE_KEY_BYTES))

    def _settings(self, data: AppSettingsInput) -> AppSettings:
        name = data.name.strip()
        if not name:
            raise InvalidAppSettingsError("The app needs a name.")
        return AppSettings(
            name=name,
            allowed_origins=normalize_origins(data.allowed_origins),
            model=check_model(self.catalog, data.model),
            anonymous_enabled=data.anonymous_enabled,
            jwt_issuer=optional_text(data.jwt_issuer),
            jwt_audience=optional_text(data.jwt_audience),
            jwks_url=optional_text(data.jwks_url),
            history_enabled=data.history_enabled,
            show_tool_activity=data.show_tool_activity,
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
