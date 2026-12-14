"""App, role, and prompt use cases. Every admin (owner or admin) may manage apps."""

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
    RoleId,
    RoleInUseError,
    RoleRecord,
    StarterRole,
)
from services.apps.validation import (
    check_claim_name,
    check_model,
    check_role_name,
    normalize_origins,
    optional_text,
)
from services.providers.contracts import ModelPluginCatalog

APP_CODE_BYTES = 9
SITE_KEY_BYTES = 24
SITE_KEY_PREFIX = "pk_"


DEFAULT_ROLE_NAME = "default"
"""Fixed in every language: host role mappings, tokens, and API keys refer to roles by name."""


@dataclass(frozen=True, slots=True)
class AppSettingsInput:
    """Settings as submitted; the service validates and normalizes them."""

    name: str
    allowed_origins: list[str] = field(default_factory=list)
    model: ModelChoice = field(default_factory=ModelChoice)
    anonymous_enabled: bool = False
    anonymous_role: str | None = None
    jwt_issuer: str | None = None
    jwt_audience: str | None = None
    jwks_url: str | None = None
    roles_claim: str = "roles"
    history_enabled: bool = True
    show_tool_activity: bool = True


@dataclass(frozen=True, slots=True)
class AppService:
    """Invariants:
    - When anonymous access is on, the anonymous role exists in the app.
    - A role cannot be deleted while it is the app's anonymous role.
    - Model choices name an installed provider plugin.
    """

    apps: AppStore
    catalog: ModelPluginCatalog
    new_token: Callable[[int], str] = secrets.token_urlsafe

    def create(self, caller: AdminCaller, data: AppSettingsInput, starter_prompt: str | None = None) -> AppRecord:
        """Anonymous access starts off.

        With a non-blank `starter_prompt` the app starts with the role `default`, that prompt published
        as version 1 and no model of its own (it uses the app's), so the admin can chat right away and
        meets roles only when adding a second one (spec UI-01, smart defaults). Without it the app has
        no roles. Raises `InvalidAppSettingsError` for a prompt that is too long.
        """
        settings = self._settings(data, role_names=set())
        starter = None
        if starter_prompt is not None and starter_prompt.strip():
            _check(starter_prompt)
            starter = StarterRole(name=DEFAULT_ROLE_NAME, prompt=starter_prompt, published_by=caller.account_id)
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
        roles = {role.name for role in self.apps.list_roles(caller.workspace_id, app_id)}
        return self.apps.update_app(caller.workspace_id, app_id, self._settings(data, roles))

    def rotate_site_key(self, caller: AdminCaller, app_id: AppId) -> AppRecord:
        return self.apps.set_site_key(caller.workspace_id, app_id, SITE_KEY_PREFIX + self.new_token(SITE_KEY_BYTES))

    def list_roles(self, caller: AdminCaller, app_id: AppId) -> list[RoleRecord]:
        self.apps.get_app(caller.workspace_id, app_id)
        return self.apps.list_roles(caller.workspace_id, app_id)

    def add_role(self, caller: AdminCaller, app_id: AppId, name: str, model: ModelChoice) -> RoleRecord:
        return self.apps.add_role(caller.workspace_id, app_id, check_role_name(name), check_model(self.catalog, model))

    def set_role_model(self, caller: AdminCaller, role_id: RoleId, model: ModelChoice) -> RoleRecord:
        return self.apps.update_role_model(caller.workspace_id, role_id, check_model(self.catalog, model))

    def delete_role(self, caller: AdminCaller, role_id: RoleId) -> None:
        role = self.apps.get_role(caller.workspace_id, role_id)
        app = self.apps.get_app(caller.workspace_id, role.app_id)
        if app.settings.anonymous_enabled and app.settings.anonymous_role == role.name:
            raise RoleInUseError
        self.apps.delete_role(caller.workspace_id, role_id)

    def _settings(self, data: AppSettingsInput, role_names: set[str]) -> AppSettings:
        name = data.name.strip()
        if not name:
            raise InvalidAppSettingsError("The app needs a name.")
        requested_role = optional_text(data.anonymous_role)
        checked_role = check_role_name(requested_role) if requested_role else None
        if data.anonymous_enabled and checked_role not in role_names:
            raise InvalidAppSettingsError("Anonymous access needs an existing role of this app.")
        anonymous_role = checked_role if data.anonymous_enabled else None
        return AppSettings(
            name=name,
            allowed_origins=normalize_origins(data.allowed_origins),
            model=check_model(self.catalog, data.model),
            anonymous_enabled=data.anonymous_enabled,
            anonymous_role=anonymous_role,
            jwt_issuer=optional_text(data.jwt_issuer),
            jwt_audience=optional_text(data.jwt_audience),
            jwks_url=optional_text(data.jwks_url),
            roles_claim=check_claim_name(data.roles_claim),
            history_enabled=data.history_enabled,
            show_tool_activity=data.show_tool_activity,
        )


@dataclass(frozen=True, slots=True)
class PromptService:
    """Draft, publish, history, and rollback of a role's prompt.

    Invariants:
    - Published versions are immutable and numbered without gaps; end users only ever get a published version.
    - Rollback copies an old version into the draft; it never changes what is published.
    """

    apps: AppStore
    prompts: PromptStore

    def state(self, caller: AdminCaller, role_id: RoleId) -> PromptState:
        role = self.apps.get_role(caller.workspace_id, role_id)
        return PromptState(
            role=role,
            draft=self.prompts.get_draft(caller.workspace_id, role_id),
            history=self.prompts.history(caller.workspace_id, role_id),
        )

    def save_draft(self, caller: AdminCaller, role_id: RoleId, content: str) -> PromptState:
        self.apps.get_role(caller.workspace_id, role_id)
        _check(content)
        self.prompts.save_draft(caller.workspace_id, role_id, content)
        return self.state(caller, role_id)

    def publish(self, caller: AdminCaller, role_id: RoleId) -> PromptState:
        """Raises `EmptyPromptError` for a blank draft and `PromptConflictError` on a concurrent publish."""
        self.apps.get_role(caller.workspace_id, role_id)
        draft = self.prompts.get_draft(caller.workspace_id, role_id)
        if not draft.strip():
            raise EmptyPromptError
        self.prompts.publish(caller.workspace_id, role_id, draft, by=caller.account_id)
        return self.state(caller, role_id)

    def rollback(self, caller: AdminCaller, role_id: RoleId, version: int) -> PromptState:
        """Copy `version` into the draft. Raises `PromptVersionNotFoundError`."""
        self.apps.get_role(caller.workspace_id, role_id)
        old = self.prompts.get_version(caller.workspace_id, role_id, version)
        self.prompts.save_draft(caller.workspace_id, role_id, old.content)
        return self.state(caller, role_id)


def _check(content: str) -> None:
    try:
        check_prompt(content)
    except PromptTooLongError as error:
        raise InvalidAppSettingsError("The prompt is too long.") from error
