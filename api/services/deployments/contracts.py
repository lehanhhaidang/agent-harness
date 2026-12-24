"""Records, ports, and errors of the deployments slice."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, NewType, Protocol
from uuid import UUID

from domain.appearance import DeploymentAppearance
from enums.channels import ChannelAccessMode, ChannelReceiveMode, DiscordReplyScope
from enums.deployments import DeploymentKind, KeySource, StandaloneAccessMode, TokenFailureReason
from libs.caller import AccountId, AppId, DeploymentId, EndUserId, WorkspaceId
from libs.rate_limits import effective_limit
from services.channels.contracts import AllowedChannelUser, ChannelDeploymentSettings, ConnectionId
from services.widget.contracts import WidgetSession

SigningKeyId = NewType("SigningKeyId", UUID)

# ---------- records ----------


@dataclass(frozen=True, slots=True)
class RateLimitValues:
    """Per-deployment rate limits as saved. None: the suggested default; 0: no limit of the deployment's own."""

    messages_per_end_user_per_minute: int | None = None
    messages_per_deployment_per_minute: int | None = None
    max_active_runs: int | None = None
    session_starts_per_ip_per_minute: int | None = None
    messages_per_api_key_per_minute: int | None = None


@dataclass(frozen=True, slots=True)
class RateLimitCeilings:
    """The system admin's ceilings. 0: no ceiling."""

    messages_per_end_user_per_minute: int = 0
    messages_per_deployment_per_minute: int = 0
    max_active_runs: int = 0
    session_starts_per_ip_per_minute: int = 0
    messages_per_api_key_per_minute: int = 0


@dataclass(frozen=True, slots=True)
class EffectiveRateLimits:
    """The limits in force. 0: unlimited."""

    messages_per_end_user_per_minute: int
    messages_per_deployment_per_minute: int
    max_active_runs: int
    session_starts_per_ip_per_minute: int
    messages_per_api_key_per_minute: int


RATE_LIMIT_FIELDS = (
    "messages_per_end_user_per_minute",
    "messages_per_deployment_per_minute",
    "max_active_runs",
    "session_starts_per_ip_per_minute",
    "messages_per_api_key_per_minute",
)
SUGGESTED_RATE_LIMITS = EffectiveRateLimits(
    messages_per_end_user_per_minute=20,
    messages_per_deployment_per_minute=300,
    max_active_runs=20,
    session_starts_per_ip_per_minute=30,
    messages_per_api_key_per_minute=60,
)
"""Suggested defaults, settled with the owner (2026-12-08)."""
MAX_RATE_LIMIT_VALUE = 100_000


def effective_rate_limits(values: RateLimitValues, ceilings: RateLimitCeilings) -> EffectiveRateLimits:
    return EffectiveRateLimits(
        **{
            name: effective_limit(getattr(values, name), getattr(SUGGESTED_RATE_LIMITS, name), getattr(ceilings, name))
            for name in RATE_LIMIT_FIELDS
        }
    )


@dataclass(frozen=True, slots=True)
class RateLimitReport:
    values: RateLimitValues
    ceilings: RateLimitCeilings
    effective: EffectiveRateLimits


@dataclass(frozen=True, slots=True)
class ValidatedSigningKey:
    """Canonical ES256 public JWK and RFC 7638 SHA-256 thumbprint ready for persistence."""

    kid: str
    jwk_thumbprint: str
    public_jwk: dict[str, str]


@dataclass(frozen=True, slots=True)
class SigningKeyRecord:
    id: SigningKeyId
    kid: str
    label: str
    jwk_thumbprint: str
    public_jwk: Mapping[str, str]
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ConsoleDeploymentInput:
    enabled: bool


@dataclass(frozen=True, slots=True)
class StandaloneDeploymentInput:
    enabled: bool
    access_mode: StandaloneAccessMode
    history_enabled: bool = True
    appearance: DeploymentAppearance = DeploymentAppearance()


@dataclass(frozen=True, slots=True)
class ChatPage:
    """A private standalone page a member of the workspace may open."""

    app_name: str
    deployment_name: str
    code: str


@dataclass(frozen=True, slots=True)
class NewDeployment:
    kind: DeploymentKind
    name: str
    code: str
    site_key: str | None
    enabled: bool = False
    connection_id: ConnectionId | None = None
    channel_settings: ChannelDeploymentSettings | None = None


@dataclass(frozen=True, slots=True)
class ChannelAccess:
    """Who a new bot serves from its first moment, and how it greets them."""

    mode: ChannelAccessMode
    allowed_users: tuple[AllowedChannelUser, ...] = ()
    welcome_message: str | None = None


@dataclass(frozen=True, slots=True)
class NewChannel:
    name: str
    connection_id: ConnectionId
    receive_mode: ChannelReceiveMode | None = None
    """None picks the one this server can use."""
    access: ChannelAccess | None = None
    """None serves anyone."""


@dataclass(frozen=True, slots=True)
class ChannelDeploymentInput:
    enabled: bool
    name: str
    history_enabled: bool
    settings: ChannelDeploymentSettings
    connection_id: ConnectionId | None = None
    """Set only when swapping the deployment's bound channel connection."""


@dataclass(frozen=True, slots=True)
class WidgetSettingsInput:
    """The full settings of a widget deployment, already normalized."""

    name: str
    enabled: bool
    history_enabled: bool
    allowed_origins: tuple[str, ...]
    anonymous_enabled: bool
    jwt_issuer: str | None
    jwt_audience: str | None
    jwks_url: str | None
    appearance: DeploymentAppearance = DeploymentAppearance()


@dataclass(frozen=True, slots=True)
class DeploymentPatch:
    """Fields to change on one deployment; `fields` names the ones the caller sent (others keep their value)."""

    fields: frozenset[str]
    name: str | None = None
    enabled: bool | None = None
    history_enabled: bool | None = None
    allowed_origins: tuple[str, ...] | None = None
    anonymous_enabled: bool | None = None
    jwt_issuer: str | None = None
    jwt_audience: str | None = None
    jwks_url: str | None = None
    access_mode: StandaloneAccessMode | None = None
    appearance: DeploymentAppearance | None = None
    receive_mode: ChannelReceiveMode | None = None
    channel_access_mode: ChannelAccessMode | None = None
    allowed_users: tuple[AllowedChannelUser, ...] | None = None
    welcome_message: str | None = None
    discord_scope: DiscordReplyScope | None = None
    mention_everyone: bool | None = None
    show_sources: bool | None = None
    connection_id: ConnectionId | None = None


COMMON_FIELDS = frozenset({"name", "enabled", "history_enabled"})
CHANNEL_FIELDS = frozenset(
    {
        "connection_id",
        "receive_mode",
        "channel_access_mode",
        "allowed_users",
        "welcome_message",
        "discord_scope",
        "mention_everyone",
        "show_sources",
    }
)
FIELDS_BY_KIND: dict[DeploymentKind, frozenset[str]] = {
    DeploymentKind.WIDGET: COMMON_FIELDS
    | {
        "allowed_origins",
        "anonymous_enabled",
        "jwt_issuer",
        "jwt_audience",
        "jwks_url",
        "appearance",
    },
    DeploymentKind.STANDALONE: COMMON_FIELDS | {"access_mode", "appearance"},
    DeploymentKind.API: COMMON_FIELDS,
    DeploymentKind.CHANNEL: COMMON_FIELDS | CHANNEL_FIELDS,
}
CREATABLE_KINDS = frozenset(FIELDS_BY_KIND)


@dataclass(frozen=True, slots=True)
class ApiDeploymentInput:
    enabled: bool
    name: str
    history_enabled: bool = True


@dataclass(frozen=True, slots=True)
class ActiveConsoleDeployment:
    id: DeploymentId
    app_id: AppId
    app_name: str
    code: str


@dataclass(frozen=True, slots=True)
class PlaygroundTarget:
    """An app's hidden `playground` deployment, where an admin chats with the draft prompt (spec UI-02)."""

    id: DeploymentId
    app_id: AppId
    code: str


@dataclass(frozen=True, slots=True)
class PlaygroundSession:
    code: str
    """The playground deployment's code, which the chat page opens."""
    session: WidgetSession


@dataclass(frozen=True, slots=True)
class PrivateStandaloneTarget:
    id: DeploymentId
    app_id: AppId
    access_mode: StandaloneAccessMode


@dataclass(frozen=True, slots=True)
class DeploymentRecord:
    id: DeploymentId
    app_id: AppId
    kind: DeploymentKind
    name: str
    code: str
    enabled: bool
    site_key: str | None
    allowed_origins: tuple[str, ...]
    anonymous_enabled: bool
    jwt_issuer: str | None
    jwt_audience: str | None
    jwks_url: str | None
    signing_keys: tuple[SigningKeyRecord, ...]
    created_at: datetime
    history_enabled: bool = True
    appearance: DeploymentAppearance = DeploymentAppearance()
    connection_id: ConnectionId | None = None
    channel: str | None = None
    channel_settings: ChannelDeploymentSettings | None = None


@dataclass(frozen=True, slots=True)
class TokenHeaderInfo:
    alg: str | None
    kid: str | None


@dataclass(frozen=True, slots=True)
class SignatureFailed:
    kind: Literal["failed"]
    reason: TokenFailureReason
    header: TokenHeaderInfo | None
    key_source: KeySource | None = None


@dataclass(frozen=True, slots=True)
class SignatureVerified:
    kind: Literal["verified"]
    header: TokenHeaderInfo
    key_source: KeySource
    payload: Mapping[str, Any]


SignatureCheckResult = SignatureFailed | SignatureVerified


@dataclass(frozen=True, slots=True)
class TokenInspectionReport:
    valid: bool
    failure_reason: TokenFailureReason | None
    header: TokenHeaderInfo | None
    key_source: KeySource | None
    subject: str | None
    expires_in_seconds: int | None
    issuer_ok: bool | None
    audience_ok: bool | None
    attributes: Mapping[str, str]


# ---------- errors ----------


class DeploymentsError(Exception):
    """Base error of the deployments slice. `message` is safe to show to the admin."""

    message = "The deployment request could not be completed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message


class DeploymentNotFoundError(DeploymentsError):
    message = "This deployment does not exist."


class SigningKeyNotFoundError(DeploymentsError):
    message = "This signing key does not exist."


class InvalidSigningKeyError(DeploymentsError):
    message = "The signing key must be a valid ES256 (EC P-256) public JWK without private key parameters."


class SigningKeyConflictError(DeploymentsError):
    message = "This signing key or key ID is already registered on the deployment."


class SigningKeyLimitReachedError(DeploymentsError):
    message = "This deployment has reached the maximum number of active signing keys."


class InvalidDeploymentKindError(DeploymentsError):
    message = "This operation is not supported for this deployment kind."


class ConsoleAdminsOnlyError(DeploymentsError):
    message = "The Setup Agent is for owners and admins of the workspace."


class InvalidDeploymentSettingsError(DeploymentsError):
    message = "Give the deployment a name of 1 to 128 characters."


class DeploymentLimitReachedError(DeploymentsError):
    message = "This app has reached the maximum number of deployments."


class InvalidRateLimitsError(DeploymentsError):
    message = f"Rate limits must be whole numbers from 0 to {MAX_RATE_LIMIT_VALUE}."


class LimitAboveCeilingError(DeploymentsError):
    message = "A rate limit is above the ceiling the operator set for this install."


class ChannelConnectionInUseError(DeploymentsError):
    message = "This connection already receives messages for another deployment."


class PublicHttpsRequiredError(DeploymentsError):
    message = "Webhook mode needs a public HTTPS address (PUBLIC_URL)."


class ChannelConnectError(DeploymentsError):
    message = "Could not connect the deployment on the messaging platform."


class ChannelDeploymentHooks(Protocol):
    """Lifecycle hooks for `channel` deployments, owned by the channels slice."""

    def prepare_create(
        self, workspace_id: WorkspaceId, connection_id: ConnectionId, receive_mode: ChannelReceiveMode | None
    ) -> ChannelDeploymentSettings: ...

    def prepare_swap(
        self,
        workspace_id: WorkspaceId,
        channel: str,
        connection_id: ConnectionId,
        current: ChannelDeploymentSettings,
    ) -> ChannelDeploymentSettings:
        """Validate a replacement connection for an existing channel deployment before disconnecting the old one.

        Raises `ConnectionNotFoundError`, `InvalidDeploymentSettingsError` (different channel kind), or
        `ChannelConnectionInUseError` (already bound to another deployment).
        """
        ...

    def validate_update(
        self, channel: str, current: ChannelDeploymentSettings, patch: DeploymentPatch
    ) -> ChannelDeploymentSettings: ...

    def sync_live(
        self,
        workspace_id: WorkspaceId,
        deployment: DeploymentRecord,
        *,
        previous_enabled: bool,
        previous_mode: ChannelReceiveMode | None,
    ) -> DeploymentRecord: ...

    def disconnect(self, workspace_id: WorkspaceId, deployment: DeploymentRecord) -> None: ...


# ---------- ports ----------


class SigningKeyValidator(Protocol):
    def validate(self, public_jwk: Mapping[str, Any]) -> ValidatedSigningKey:
        """Verify an EC P-256 public JWK, assign or preserve `kid`, and compute its RFC 7638 thumbprint.

        Raises `InvalidSigningKeyError` if private/symmetric parameters are present or curve validation fails.
        """
        ...


class HostTokenInspector(Protocol):
    def check_signature(
        self,
        token: str,
        *,
        signing_keys: Mapping[str, Mapping[str, str]],
        jwks_url: str | None,
    ) -> SignatureCheckResult:
        """Verify only the ES256 cryptographic signature (static keys first, `jwks_url` fallback).

        Never mutates state and never trusts `jku`/`x5u` headers.
        """
        ...


class DeploymentStore(Protocol):
    """Every operation filters by `workspace_id`; resources outside it behave as missing."""

    def list_by_app(self, workspace_id: WorkspaceId, app_id: AppId) -> list[DeploymentRecord]:
        """Raises `AppNotFoundError` when the app does not exist in `workspace_id`."""
        ...

    def get_deployment(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> DeploymentRecord:
        """Raises `DeploymentNotFoundError`."""
        ...

    def create_deployment(
        self, workspace_id: WorkspaceId, app_id: AppId, new: NewDeployment, *, max_per_app: int
    ) -> DeploymentRecord:
        """Create a disabled deployment. Raises `AppNotFoundError` or `DeploymentLimitReachedError`."""
        ...

    def save_widget(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, data: WidgetSettingsInput
    ) -> DeploymentRecord:
        """Replace a widget's settings. Raises `DeploymentNotFoundError`."""
        ...

    def save_standalone(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, name: str, data: StandaloneDeploymentInput
    ) -> DeploymentRecord:
        """Replace a standalone page's settings."""
        ...

    def save_api(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, data: ApiDeploymentInput
    ) -> DeploymentRecord: ...

    def save_channel(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, data: ChannelDeploymentInput
    ) -> DeploymentRecord: ...

    def rotate_site_key(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, site_key: str
    ) -> DeploymentRecord:
        """Raises `DeploymentNotFoundError` or `InvalidDeploymentKindError` (not a widget)."""
        ...

    def delete_deployment(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> None:
        """Raises `DeploymentNotFoundError` or `InvalidDeploymentKindError` (console)."""
        ...

    def list_chat_pages(self, workspace_id: WorkspaceId) -> list[ChatPage]:
        """Enabled private standalone pages of the workspace."""
        ...

    def upsert_api_deployment(
        self, workspace_id: WorkspaceId, app_id: AppId, *, default_code: str, data: ApiDeploymentInput
    ) -> DeploymentRecord:
        """Create or update the app's primary `api` deployment. Raises `AppNotFoundError`."""
        ...

    def get_rate_limits(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> RateLimitValues:
        """Raises `DeploymentNotFoundError`."""
        ...

    def set_rate_limits(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, values: RateLimitValues
    ) -> RateLimitValues:
        """Replace the deployment's saved limits. Raises `DeploymentNotFoundError`."""
        ...

    def add_signing_key(
        self,
        workspace_id: WorkspaceId,
        deployment_id: DeploymentId,
        *,
        label: str,
        key: ValidatedSigningKey,
        max_keys: int,
    ) -> SigningKeyRecord:
        """Persist `key` on `deployment_id`.

        Concurrency: locks the `deployments` row with `SELECT ... FOR UPDATE` to enforce `max_keys`
        atomically, and relies on unique `(workspace_id, deployment_id, kid)` and
        `(workspace_id, deployment_id, jwk_thumbprint)` constraints for deduplication.
        Raises `DeploymentNotFoundError`, `SigningKeyLimitReachedError`, or `SigningKeyConflictError`.
        """
        ...

    def delete_signing_key(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, key_id: SigningKeyId) -> None:
        """Raises `DeploymentNotFoundError` or `SigningKeyNotFoundError`."""
        ...

    def upsert_console_deployment(
        self,
        workspace_id: WorkspaceId,
        app_id: AppId,
        *,
        default_code: str,
        data: ConsoleDeploymentInput,
    ) -> DeploymentRecord:
        """Create or update `app_id`'s single `console` deployment.

        Concurrency: locks the `workspaces` row (`SELECT ... FOR UPDATE`), disables any previously
        enabled `console` deployment in `workspace_id` when `data.enabled` is true, and relies on
        PostgreSQL partial unique indexes (`uq_deployments_workspace_app_console` and
        `uq_deployments_workspace_active_console`) as database-level guards.
        Raises `AppNotFoundError`.
        """
        ...

    def find_active_console(self, workspace_id: WorkspaceId) -> ActiveConsoleDeployment | None:
        """Return the active `console` deployment, or None."""
        ...

    def ensure_playground(self, workspace_id: WorkspaceId, app_id: AppId, *, default_code: str) -> PlaygroundTarget:
        """The app's `playground` deployment, created with `default_code` the first time.

        Concurrency: locks the app row, and the partial unique index `uq_deployments_app_playground` keeps
        one per app. Raises `AppNotFoundError` when the app is not in `workspace_id`.
        """
        ...

    def upsert_account_end_user(
        self,
        workspace_id: WorkspaceId,
        app_id: AppId,
        deployment_id: DeploymentId,
        account_id: AccountId,
    ) -> EndUserId:
        """Return the end user for `(workspace_id, deployment_id, "account:<account_id>")`, linked to `account_id`."""
        ...

    def upsert_standalone_deployment(
        self,
        workspace_id: WorkspaceId,
        app_id: AppId,
        *,
        default_code: str,
        data: StandaloneDeploymentInput,
    ) -> DeploymentRecord:
        """Create or update `app_id`'s primary `standalone` deployment (`public` or `private`)."""
        ...

    def find_standalone_for_account(
        self,
        workspace_id: WorkspaceId,
        code: str,
    ) -> PrivateStandaloneTarget | None:
        """Return the enabled `standalone` deployment with `code` in `workspace_id`, or None."""
        ...


class AdminToolsAttachedError(DeploymentsError):
    """An app with admin tools cannot open a channel outside the Admin UI (spec P4-02, item 6)."""

    message = "This app has admin tools, so it stays in the Admin UI. Detach its admin tools first."


class ConsoleReservedError(DeploymentsError):
    """The Admin UI assistant is the Setup Agent; no other app gets a `console` deployment (spec P4-03, item 9)."""

    message = "The Admin UI assistant is the Setup Agent. Turn it on or off in the workspace settings."
