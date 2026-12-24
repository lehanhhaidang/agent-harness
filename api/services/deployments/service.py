"""Manage deployments, their signing keys, and dry-run token inspection."""

import math
import secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from domain.appearance import DeploymentAppearance, InvalidAppearanceError, normalize_appearance
from enums.accounts import AccountStatus
from enums.deployments import DeploymentKind, StandaloneAccessMode, TokenFailureReason
from libs.caller import AdminCaller, AppId, DeploymentId, EndUserCaller
from services.accounts.contracts import AccountStore, InvalidSessionError
from services.admin_tools.contracts import AdminToolUse
from services.apps.contracts import InvalidAppSettingsError
from services.apps.validation import normalize_origins, optional_text
from services.channels.contracts import ConnectionId
from services.deployments.contracts import (
    CREATABLE_KINDS,
    FIELDS_BY_KIND,
    MAX_RATE_LIMIT_VALUE,
    RATE_LIMIT_FIELDS,
    ActiveConsoleDeployment,
    AdminToolsAttachedError,
    ApiDeploymentInput,
    ChannelDeploymentHooks,
    ChannelDeploymentInput,
    ChatPage,
    ConsoleAdminsOnlyError,
    ConsoleDeploymentInput,
    ConsoleReservedError,
    DeploymentNotFoundError,
    DeploymentPatch,
    DeploymentRecord,
    DeploymentStore,
    HostTokenInspector,
    InvalidDeploymentKindError,
    InvalidDeploymentSettingsError,
    InvalidRateLimitsError,
    InvalidSigningKeyError,
    LimitAboveCeilingError,
    NewChannel,
    NewDeployment,
    PlaygroundSession,
    RateLimitCeilings,
    RateLimitReport,
    RateLimitValues,
    SignatureVerified,
    SigningKeyId,
    SigningKeyRecord,
    SigningKeyValidator,
    StandaloneDeploymentInput,
    TokenInspectionReport,
    WidgetSettingsInput,
    effective_rate_limits,
)
from services.widget.contracts import WidgetSession, WidgetTokenCodec

CONSOLE_CODE_BYTES = 9
SITE_KEY_BYTES = 24
SITE_KEY_PREFIX = "pk_"
MAX_LABEL_LENGTH = 128
TOKEN_LEEWAY_SECONDS = 30
ATTRIBUTE_CLAIMS = ("name", "email")


@dataclass(frozen=True, slots=True)
class DeploymentService:
    """Invariants:
    - Every query and write is scoped to `caller.workspace_id`.
    - `verify_token` runs without opening any write transaction or mutating `end_users`, and returns
      claim details only after cryptographic `ES256` signature verification succeeds.
    """

    store: DeploymentStore
    accounts: AccountStore
    key_validator: SigningKeyValidator
    inspector: HostTokenInspector
    widget_tokens: WidgetTokenCodec
    clock: Callable[[], datetime]
    max_signing_keys: int
    widget_token_ttl: int
    rate_limit_ceilings: Callable[[], RateLimitCeilings]
    new_token: Callable[[int], str] = secrets.token_urlsafe
    max_per_app: Callable[[], int] = lambda: 20
    admin_tools: AdminToolUse | None = None
    """Keeps apps with admin tools in the Admin UI; None checks nothing (no admin tools exist)."""
    channel_hooks: ChannelDeploymentHooks | None = None
    """Connects and disconnects messaging channel deployments (specs P4-08, P4-12)."""

    def list_by_app(self, caller: AdminCaller, app_id: AppId) -> list[DeploymentRecord]:
        return self.store.list_by_app(caller.workspace_id, app_id)

    def upsert_console(self, caller: AdminCaller, app_id: AppId, data: ConsoleDeploymentInput) -> DeploymentRecord:
        """Refused since P4-03: the Setup Agent is the only Admin UI assistant, and its own `console` deployment is
        written through `DeploymentStore.upsert_console_deployment`. Raises `ConsoleReservedError`."""
        del caller, app_id, data
        raise ConsoleReservedError

    def get_active_console(self, caller: AdminCaller) -> ActiveConsoleDeployment | None:
        return self.store.find_active_console(caller.workspace_id)

    def upsert_standalone(
        self, caller: AdminCaller, app_id: AppId, data: StandaloneDeploymentInput
    ) -> DeploymentRecord:
        self._may_open(caller, app_id, opening=data.enabled)
        return self.store.upsert_standalone_deployment(
            caller.workspace_id,
            app_id,
            default_code=self.new_token(CONSOLE_CODE_BYTES),
            data=data,
        )

    def create(self, caller: AdminCaller, app_id: AppId, kind: DeploymentKind, name: str) -> DeploymentRecord:
        """A new, disabled widget, standalone, or api deployment."""
        if kind not in CREATABLE_KINDS or kind is DeploymentKind.CHANNEL:
            raise InvalidDeploymentKindError
        site_key = SITE_KEY_PREFIX + self.new_token(SITE_KEY_BYTES) if kind is DeploymentKind.WIDGET else None
        return self.store.create_deployment(
            caller.workspace_id,
            app_id,
            NewDeployment(
                kind=kind, name=_check_name(name), code=self.new_token(CONSOLE_CODE_BYTES), site_key=site_key
            ),
            max_per_app=self.max_per_app(),
        )

    def create_channel(self, caller: AdminCaller, app_id: AppId, new: NewChannel) -> DeploymentRecord:
        """Create an enabled channel deployment bound to a connection and connect it immediately."""
        if self.channel_hooks is None:
            raise InvalidDeploymentKindError
        self._may_open(caller, app_id, opening=True)
        settings = self.channel_hooks.prepare_create(caller.workspace_id, new.connection_id, new.receive_mode)
        if (access := new.access) is not None:
            settings = replace(
                settings,
                access_mode=access.mode,
                allowed_users=access.allowed_users,
                welcome_message=access.welcome_message,
            )
        created = self.store.create_deployment(
            caller.workspace_id,
            app_id,
            NewDeployment(
                kind=DeploymentKind.CHANNEL,
                name=_check_name(new.name),
                code=self.new_token(CONSOLE_CODE_BYTES),
                site_key=None,
                enabled=True,
                connection_id=new.connection_id,
                channel_settings=settings,
            ),
            max_per_app=self.max_per_app(),
        )
        return self.channel_hooks.sync_live(caller.workspace_id, created, previous_enabled=False, previous_mode=None)

    def update(self, caller: AdminCaller, deployment_id: DeploymentId, patch: DeploymentPatch) -> DeploymentRecord:
        """Change the sent fields of a widget, standalone, or api deployment; the others keep their value.

        Raises `InvalidDeploymentKindError` for `console`, `InvalidDeploymentSettingsError` for fields of another
        kind or invalid values."""
        current = self.store.get_deployment(caller.workspace_id, deployment_id)
        allowed = FIELDS_BY_KIND.get(current.kind)
        if allowed is None:
            raise InvalidDeploymentKindError
        extra = patch.fields - allowed
        if extra:
            raise InvalidDeploymentSettingsError(
                f"A {current.kind.value} deployment has no setting {', '.join(sorted(extra))}."
            )

        def pick[T](name: str, value: T) -> T:
            return getattr(patch, name) if name in patch.fields else value

        name = _check_name(pick("name", current.name))
        enabled = bool(pick("enabled", current.enabled))
        self._may_open(caller, current.app_id, opening=enabled and not current.enabled)
        history = bool(pick("history_enabled", current.history_enabled))
        if current.kind is DeploymentKind.WIDGET:
            return self.store.save_widget(
                caller.workspace_id, deployment_id, _widget_settings(current, patch, name, enabled, history)
            )
        if current.kind is DeploymentKind.STANDALONE:
            data = StandaloneDeploymentInput(
                enabled=enabled,
                access_mode=pick(
                    "access_mode",
                    StandaloneAccessMode.PUBLIC if current.anonymous_enabled else StandaloneAccessMode.PRIVATE,
                ),
                history_enabled=history,
                appearance=_check_appearance(pick("appearance", current.appearance)),
            )
            return self.store.save_standalone(caller.workspace_id, deployment_id, name, data)
        if current.kind is DeploymentKind.CHANNEL:
            if current.channel_settings is None:
                raise InvalidDeploymentKindError
            base = ChannelDeploymentInput(
                enabled=enabled, name=name, history_enabled=history, settings=current.channel_settings
            )
            return self._update_channel(caller, current, patch, base)
        return self.store.save_api(
            caller.workspace_id, deployment_id, ApiDeploymentInput(enabled=enabled, name=name, history_enabled=history)
        )

    def _update_channel(
        self,
        caller: AdminCaller,
        current: DeploymentRecord,
        patch: DeploymentPatch,
        base: ChannelDeploymentInput,
    ) -> DeploymentRecord:
        if self.channel_hooks is None or current.channel is None or current.channel_settings is None:
            raise InvalidDeploymentKindError
        swapping = "connection_id" in patch.fields and patch.connection_id != current.connection_id
        new_connection_id: ConnectionId | None = None
        settings = current.channel_settings
        if swapping:
            if patch.connection_id is None:
                raise InvalidDeploymentSettingsError("A channel deployment must be linked to a connection.")
            new_connection_id = patch.connection_id
            settings = self.channel_hooks.prepare_swap(
                caller.workspace_id, current.channel, new_connection_id, settings
            )
        next_settings = self.channel_hooks.validate_update(current.channel, settings, patch)
        if swapping:
            self.channel_hooks.disconnect(caller.workspace_id, current)
        saved = self.store.save_channel(
            caller.workspace_id,
            current.id,
            ChannelDeploymentInput(
                enabled=base.enabled,
                name=base.name,
                history_enabled=base.history_enabled,
                settings=next_settings,
                connection_id=new_connection_id,
            ),
        )
        return self.channel_hooks.sync_live(
            caller.workspace_id,
            saved,
            previous_enabled=False if swapping else current.enabled,
            previous_mode=None if swapping else current.channel_settings.receive_mode,
        )

    def _may_open(self, caller: AdminCaller, app_id: AppId, *, opening: bool) -> None:
        """Raises `AdminToolsAttachedError` when a channel outside the Admin UI would open on an app with admin
        tools (spec P4-02, item 6)."""
        if opening and self.admin_tools is not None and self.admin_tools.has_admin_tools(caller.workspace_id, app_id):
            raise AdminToolsAttachedError

    def rotate_site_key(self, caller: AdminCaller, deployment_id: DeploymentId) -> DeploymentRecord:
        """A new public site key for a widget; embeds using the old one stop admitting anonymous visitors."""
        return self.store.rotate_site_key(
            caller.workspace_id, deployment_id, SITE_KEY_PREFIX + self.new_token(SITE_KEY_BYTES)
        )

    def delete(self, caller: AdminCaller, deployment_id: DeploymentId) -> None:
        """Raises `DeploymentNotFoundError` or `InvalidDeploymentKindError` (console)."""
        current = self.store.get_deployment(caller.workspace_id, deployment_id)
        if current.kind is DeploymentKind.CHANNEL and self.channel_hooks is not None:
            self.channel_hooks.disconnect(caller.workspace_id, current)
        self.store.delete_deployment(caller.workspace_id, deployment_id)

    def disconnect(self, caller: AdminCaller, deployment: DeploymentRecord) -> None:
        """Let go of the bot of a deployment that is already deleted."""
        if self.channel_hooks is not None:
            self.channel_hooks.disconnect(caller.workspace_id, deployment)

    def list_chat_pages(self, caller: AdminCaller) -> list[ChatPage]:
        """The private standalone pages every member may open (the landing page of members)."""
        return self.store.list_chat_pages(caller.workspace_id)

    def upsert_api(self, caller: AdminCaller, app_id: AppId, data: ApiDeploymentInput) -> DeploymentRecord:
        """Raises `InvalidDeploymentSettingsError` for a name outside 1 to 128 characters."""
        name = data.name.strip()
        if not 0 < len(name) <= MAX_LABEL_LENGTH:
            raise InvalidDeploymentSettingsError
        self._may_open(caller, app_id, opening=data.enabled)
        return self.store.upsert_api_deployment(
            caller.workspace_id,
            app_id,
            default_code=self.new_token(CONSOLE_CODE_BYTES),
            data=ApiDeploymentInput(enabled=data.enabled, name=name, history_enabled=data.history_enabled),
        )

    def issue_standalone_session(self, caller: AdminCaller, code: str) -> WidgetSession:
        member = self.accounts.find_membership(caller.account_id, caller.workspace_id)
        if member is None or member.account.status is not AccountStatus.ACTIVE:
            raise InvalidSessionError
        target = self.store.find_standalone_for_account(caller.workspace_id, code)
        if target is None:
            raise DeploymentNotFoundError
        if target.access_mode is not StandaloneAccessMode.PRIVATE:
            raise InvalidDeploymentKindError
        end_user_id = self.store.upsert_account_end_user(
            caller.workspace_id, target.app_id, target.id, member.account.id
        )
        session_caller = EndUserCaller(
            workspace_id=caller.workspace_id,
            app_id=target.app_id,
            deployment_id=target.id,
            end_user_id=end_user_id,
            attributes={
                "id": str(member.account.id),
                "name": member.account.name,
                "email": member.account.email,
            },
        )
        return WidgetSession(
            token=self.widget_tokens.issue(session_caller),
            expires_in=self.widget_token_ttl,
            caller=session_caller,
        )

    def issue_playground_session(self, caller: AdminCaller, app_id: AppId) -> PlaygroundSession:
        """A chat session on the app's hidden `playground` deployment (spec UI-02).

        Runs there answer with the app's draft prompt and keep no history. Raises `AppNotFoundError`.
        """
        member = self.accounts.find_membership(caller.account_id, caller.workspace_id)
        if member is None or member.account.status is not AccountStatus.ACTIVE:
            raise InvalidSessionError
        target = self.store.ensure_playground(
            caller.workspace_id, app_id, default_code=self.new_token(CONSOLE_CODE_BYTES)
        )
        end_user_id = self.store.upsert_account_end_user(
            caller.workspace_id, target.app_id, target.id, member.account.id
        )
        session_caller = EndUserCaller(
            workspace_id=caller.workspace_id,
            app_id=target.app_id,
            deployment_id=target.id,
            end_user_id=end_user_id,
            attributes={
                "id": str(member.account.id),
                "name": member.account.name,
                "email": member.account.email,
            },
        )
        session = WidgetSession(
            token=self.widget_tokens.issue(session_caller),
            expires_in=self.widget_token_ttl,
            caller=session_caller,
        )
        return PlaygroundSession(code=target.code, session=session)

    def issue_console_session(self, caller: AdminCaller) -> WidgetSession:
        member = self.accounts.find_membership(caller.account_id, caller.workspace_id)
        if member is None or member.account.status is not AccountStatus.ACTIVE:
            raise InvalidSessionError
        if not caller.administers:
            raise ConsoleAdminsOnlyError
        active = self.store.find_active_console(caller.workspace_id)
        if active is None:
            raise DeploymentNotFoundError
        end_user_id = self.store.upsert_account_end_user(
            caller.workspace_id, active.app_id, active.id, member.account.id
        )
        session_caller = EndUserCaller(
            workspace_id=caller.workspace_id,
            app_id=active.app_id,
            deployment_id=active.id,
            end_user_id=end_user_id,
            attributes={
                "id": str(member.account.id),
                "name": member.account.name,
                "email": member.account.email,
            },
        )
        return WidgetSession(
            token=self.widget_tokens.issue(session_caller),
            expires_in=self.widget_token_ttl,
            caller=session_caller,
        )

    def add_signing_key(
        self,
        caller: AdminCaller,
        deployment_id: DeploymentId,
        *,
        label: str,
        public_jwk: Mapping[str, Any],
    ) -> SigningKeyRecord:
        self._require_jwt_deployment(caller, deployment_id)
        cleaned_label = label.strip()
        if not (0 < len(cleaned_label) <= MAX_LABEL_LENGTH):
            raise InvalidSigningKeyError(f"Give the signing key a label of 1 to {MAX_LABEL_LENGTH} characters.")
        validated = self.key_validator.validate(public_jwk)
        return self.store.add_signing_key(
            caller.workspace_id,
            deployment_id,
            label=cleaned_label,
            key=validated,
            max_keys=self.max_signing_keys,
        )

    def delete_signing_key(self, caller: AdminCaller, deployment_id: DeploymentId, key_id: SigningKeyId) -> None:
        self.store.delete_signing_key(caller.workspace_id, deployment_id, key_id)

    def verify_token(self, caller: AdminCaller, deployment_id: DeploymentId, token: str) -> TokenInspectionReport:
        deployment = self._require_jwt_deployment(caller, deployment_id)
        sig = self.inspector.check_signature(
            token,
            signing_keys={key.kid: key.public_jwk for key in deployment.signing_keys},
            jwks_url=deployment.jwks_url,
        )
        if sig.kind == "failed":
            return TokenInspectionReport(
                valid=False,
                failure_reason=sig.reason,
                header=sig.header,
                key_source=sig.key_source,
                subject=None,
                expires_in_seconds=None,
                issuer_ok=None,
                audience_ok=None,
                attributes={},
            )
        return _evaluate_claims(sig, deployment, self.clock())

    def get_rate_limits(self, caller: AdminCaller, deployment_id: DeploymentId) -> RateLimitReport:
        values = self.store.get_rate_limits(caller.workspace_id, deployment_id)
        return self._rate_limit_report(values)

    def set_rate_limits(
        self, caller: AdminCaller, deployment_id: DeploymentId, values: RateLimitValues
    ) -> RateLimitReport:
        """Raises `InvalidRateLimitsError`, `LimitAboveCeilingError`, or `DeploymentNotFoundError`."""
        ceilings = self.rate_limit_ceilings()
        for name in RATE_LIMIT_FIELDS:
            value = getattr(values, name)
            if value is None:
                continue
            if not 0 <= value <= MAX_RATE_LIMIT_VALUE:
                raise InvalidRateLimitsError
            ceiling = getattr(ceilings, name)
            if ceiling and value > ceiling:
                raise LimitAboveCeilingError(
                    f"{name.replace('_', ' ').capitalize()} may be at most {ceiling} on this install."
                )
        saved = self.store.set_rate_limits(caller.workspace_id, deployment_id, values)
        return self._rate_limit_report(saved)

    def _rate_limit_report(self, values: RateLimitValues) -> RateLimitReport:
        ceilings = self.rate_limit_ceilings()
        return RateLimitReport(values=values, ceilings=ceilings, effective=effective_rate_limits(values, ceilings))

    def _require_jwt_deployment(self, caller: AdminCaller, deployment_id: DeploymentId) -> DeploymentRecord:
        deployment = self.store.get_deployment(caller.workspace_id, deployment_id)
        if deployment.kind in {DeploymentKind.CONSOLE, DeploymentKind.STANDALONE}:
            raise InvalidDeploymentKindError
        return deployment


def _evaluate_claims(
    sig: SignatureVerified,
    deployment: DeploymentRecord,
    now: datetime,
) -> TokenInspectionReport:
    payload = sig.payload
    expires_in, exp_ok = _check_expiry(payload.get("exp"), now.timestamp())
    issuer_ok = deployment.jwt_issuer is None or payload.get("iss") == deployment.jwt_issuer
    audience_ok = _check_audience(payload.get("aud"), deployment.jwt_audience)
    raw_sub = payload.get("sub")
    subject = raw_sub if isinstance(raw_sub, str) and raw_sub else None
    attributes = {name: payload[name] for name in ATTRIBUTE_CLAIMS if isinstance(payload.get(name), str)}

    reason = _first_claim_failure(
        exp_ok=exp_ok,
        issuer_ok=issuer_ok,
        audience_ok=audience_ok,
        has_subject=subject is not None,
    )
    return TokenInspectionReport(
        valid=reason is None,
        failure_reason=reason,
        header=sig.header,
        key_source=sig.key_source,
        subject=subject,
        expires_in_seconds=expires_in,
        issuer_ok=issuer_ok,
        audience_ok=audience_ok,
        attributes=attributes,
    )


def _check_expiry(raw_exp: Any, now_epoch: float) -> tuple[int | None, bool]:
    if isinstance(raw_exp, bool) or not isinstance(raw_exp, int | float):
        return (None, False)
    remaining = math.floor(float(raw_exp) - now_epoch)
    return (remaining, float(raw_exp) + TOKEN_LEEWAY_SECONDS >= now_epoch)


def _check_audience(raw_aud: Any, expected: str | None) -> bool:
    if expected is None:
        return True
    if isinstance(raw_aud, str):
        return raw_aud == expected
    if isinstance(raw_aud, list) and all(isinstance(item, str) for item in raw_aud):
        return expected in raw_aud
    return False


def _first_claim_failure(
    *,
    exp_ok: bool,
    issuer_ok: bool,
    audience_ok: bool,
    has_subject: bool,
) -> TokenFailureReason | None:
    checks = (
        (exp_ok, TokenFailureReason.EXPIRED),
        (issuer_ok, TokenFailureReason.WRONG_ISSUER),
        (audience_ok, TokenFailureReason.WRONG_AUDIENCE),
        (has_subject, TokenFailureReason.MISSING_SUBJECT),
    )
    for passed, reason in checks:
        if not passed:
            return reason
    return None


def _check_name(name: str) -> str:
    cleaned = name.strip()
    if not 0 < len(cleaned) <= MAX_LABEL_LENGTH:
        raise InvalidDeploymentSettingsError
    return cleaned


def _widget_settings(
    current: DeploymentRecord, patch: DeploymentPatch, name: str, enabled: bool, history: bool
) -> WidgetSettingsInput:
    def pick[T](field: str, value: T) -> T:
        return getattr(patch, field) if field in patch.fields else value

    anonymous_enabled = bool(pick("anonymous_enabled", current.anonymous_enabled))
    try:
        origins = normalize_origins(list(pick("allowed_origins", current.allowed_origins)))
    except InvalidAppSettingsError as error:
        raise InvalidDeploymentSettingsError(error.message) from error
    return WidgetSettingsInput(
        name=name,
        enabled=enabled,
        history_enabled=history,
        allowed_origins=origins,
        anonymous_enabled=anonymous_enabled,
        jwt_issuer=optional_text(pick("jwt_issuer", current.jwt_issuer)),
        jwt_audience=optional_text(pick("jwt_audience", current.jwt_audience)),
        jwks_url=optional_text(pick("jwks_url", current.jwks_url)),
        appearance=_check_appearance(pick("appearance", current.appearance)),
    )


def _check_appearance(value: DeploymentAppearance | None) -> DeploymentAppearance:
    if value is None:
        return DeploymentAppearance()
    try:
        return normalize_appearance(value)
    except InvalidAppearanceError as error:
        raise InvalidDeploymentSettingsError(error.message) from error
