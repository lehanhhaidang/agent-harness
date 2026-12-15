"""Records, ports, and errors of the deployments slice."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, NewType, Protocol
from uuid import UUID

from domain.appearance import DeploymentAppearance
from enums.accounts import WorkspaceRole
from enums.deployments import DeploymentKind, KeySource, RoleMatchMode, StandaloneAccessMode, TokenFailureReason
from libs.caller import AccountId, AppId, DeploymentId, EndUserId, RoleId, WorkspaceId
from libs.rate_limits import effective_limit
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
    """Operator ceilings from the environment. 0: no ceiling."""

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
class RoleMappingInput:
    external_role: str
    role_id: RoleId


@dataclass(frozen=True, slots=True)
class RoleMappingEntry:
    external_role: str
    role_id: RoleId
    role_name: str


@dataclass(frozen=True, slots=True)
class AppRoleSummary:
    id: RoleId
    name: str
    prompt_published: bool


@dataclass(frozen=True, slots=True)
class ConsoleDeploymentInput:
    enabled: bool
    owner_role_id: RoleId | None = None
    admin_role_id: RoleId | None = None


@dataclass(frozen=True, slots=True)
class StandaloneDeploymentInput:
    enabled: bool
    access_mode: StandaloneAccessMode
    anonymous_role_id: RoleId | None = None
    owner_role_id: RoleId | None = None
    admin_role_id: RoleId | None = None
    history_enabled: bool = True
    member_role_id: RoleId | None = None
    appearance: DeploymentAppearance = DeploymentAppearance()


@dataclass(frozen=True, slots=True)
class ChatPage:
    """A private standalone page the signed-in account may open."""

    app_name: str
    deployment_name: str
    code: str


@dataclass(frozen=True, slots=True)
class NewDeployment:
    kind: DeploymentKind
    name: str
    code: str
    site_key: str | None


@dataclass(frozen=True, slots=True)
class WidgetSettingsInput:
    """The full settings of a widget deployment, already normalized."""

    name: str
    enabled: bool
    history_enabled: bool
    allowed_origins: tuple[str, ...]
    anonymous_enabled: bool
    anonymous_role_id: RoleId | None
    jwt_issuer: str | None
    jwt_audience: str | None
    jwks_url: str | None
    roles_claim: str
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
    anonymous_role_id: RoleId | None = None
    jwt_issuer: str | None = None
    jwt_audience: str | None = None
    jwks_url: str | None = None
    roles_claim: str | None = None
    access_mode: StandaloneAccessMode | None = None
    owner_role_id: RoleId | None = None
    admin_role_id: RoleId | None = None
    member_role_id: RoleId | None = None
    appearance: DeploymentAppearance | None = None


COMMON_FIELDS = frozenset({"name", "enabled", "history_enabled"})
FIELDS_BY_KIND: dict[DeploymentKind, frozenset[str]] = {
    DeploymentKind.WIDGET: COMMON_FIELDS
    | {
        "allowed_origins",
        "anonymous_enabled",
        "anonymous_role_id",
        "jwt_issuer",
        "jwt_audience",
        "jwks_url",
        "roles_claim",
        "appearance",
    },
    DeploymentKind.STANDALONE: COMMON_FIELDS
    | {"access_mode", "anonymous_role_id", "owner_role_id", "admin_role_id", "member_role_id", "appearance"},
    DeploymentKind.API: COMMON_FIELDS,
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
    role: str
    role_id: RoleId


@dataclass(frozen=True, slots=True)
class PlaygroundTarget:
    """An app's hidden `playground` deployment and the role an admin chats as there (spec UI-02)."""

    id: DeploymentId
    app_id: AppId
    code: str
    role: str
    role_id: RoleId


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
    mapped_role: str | None
    mapped_role_id: RoleId | None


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
    anonymous_role_id: RoleId | None
    jwt_issuer: str | None
    jwt_audience: str | None
    jwks_url: str | None
    roles_claim: str
    role_match_mode: RoleMatchMode
    signing_keys: tuple[SigningKeyRecord, ...]
    role_mappings: tuple[RoleMappingEntry, ...]
    created_at: datetime
    history_enabled: bool = True
    appearance: DeploymentAppearance = DeploymentAppearance()


@dataclass(frozen=True, slots=True)
class TokenHeaderInfo:
    alg: str | None
    kid: str | None


@dataclass(frozen=True, slots=True)
class MatchedRoleInfo:
    id: RoleId
    name: str
    prompt_published: bool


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
    raw_roles: tuple[str, ...]
    matched_roles: tuple[MatchedRoleInfo, ...]
    unmatched_roles: tuple[str, ...]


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


class InvalidRoleMappingError(DeploymentsError):
    message = "Some role mappings are invalid or contain duplicate external roles."


class UnknownDeploymentRolesError(DeploymentsError):
    message = "Every mapped role must belong to this deployment's app."


class InvalidDeploymentKindError(DeploymentsError):
    message = "This operation is not supported for this deployment kind."


class ConsoleRoleNotMappedError(DeploymentsError):
    message = "Your workspace role does not have an app role assigned on the active console deployment."


class StandaloneRoleNotMappedError(DeploymentsError):
    message = "Your workspace role does not have an app role assigned on this standalone chat page."


class InvalidDeploymentSettingsError(DeploymentsError):
    message = "Give the deployment a name of 1 to 128 characters."


class PrimaryDeploymentError(DeploymentsError):
    message = "The app's first widget deployment cannot be deleted; turn it off instead."


class DeploymentLimitReachedError(DeploymentsError):
    message = "This app has reached the maximum number of deployments."


class InvalidRateLimitsError(DeploymentsError):
    message = f"Rate limits must be whole numbers from 0 to {MAX_RATE_LIMIT_VALUE}."


class LimitAboveCeilingError(DeploymentsError):
    message = "A rate limit is above the ceiling the operator set for this install."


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

    def list_app_roles(self, workspace_id: WorkspaceId, app_id: AppId) -> list[AppRoleSummary]: ...

    def create_deployment(
        self, workspace_id: WorkspaceId, app_id: AppId, new: NewDeployment, *, max_per_app: int
    ) -> DeploymentRecord:
        """Create a disabled deployment. Raises `AppNotFoundError` or `DeploymentLimitReachedError`."""
        ...

    def save_widget(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, data: WidgetSettingsInput
    ) -> DeploymentRecord:
        """Replace a widget's settings. Raises `DeploymentNotFoundError` or `UnknownDeploymentRolesError`."""
        ...

    def save_standalone(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, name: str, data: StandaloneDeploymentInput
    ) -> DeploymentRecord:
        """Replace a standalone page's settings and role mappings."""
        ...

    def save_api(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, data: ApiDeploymentInput
    ) -> DeploymentRecord: ...

    def rotate_site_key(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, site_key: str
    ) -> DeploymentRecord:
        """Raises `DeploymentNotFoundError` or `InvalidDeploymentKindError` (not a widget)."""
        ...

    def delete_deployment(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> None:
        """Raises `DeploymentNotFoundError`, `InvalidDeploymentKindError` (console), or `PrimaryDeploymentError`."""
        ...

    def list_chat_pages(self, workspace_id: WorkspaceId, workspace_role: WorkspaceRole) -> list[ChatPage]:
        """Enabled private standalone pages of the workspace that map `workspace_role` to an app role."""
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

    def set_role_mapping(
        self,
        workspace_id: WorkspaceId,
        deployment_id: DeploymentId,
        *,
        mode: RoleMatchMode,
        mappings: Sequence[RoleMappingInput],
    ) -> DeploymentRecord:
        """Replace `role_match_mode` and `deployment_role_mappings` in one transaction.

        Concurrency: locks the `deployments` row with `SELECT ... FOR UPDATE` while verifying
        every target `role_id` belongs to the deployment's app and replacing the mappings.
        Raises `DeploymentNotFoundError` or `UnknownDeploymentRolesError`.
        """
        ...

    def upsert_console_deployment(
        self,
        workspace_id: WorkspaceId,
        app_id: AppId,
        *,
        default_code: str,
        data: ConsoleDeploymentInput,
    ) -> DeploymentRecord:
        """Create or update `app_id`'s single `console` deployment and its `owner`/`admin` role mappings.

        Concurrency: locks the `workspaces` row (`SELECT ... FOR UPDATE`), disables any previously
        enabled `console` deployment in `workspace_id` when `data.enabled` is true, and relies on
        PostgreSQL partial unique indexes (`uq_deployments_workspace_app_console` and
        `uq_deployments_workspace_active_console`) as database-level guards.
        Raises `AppNotFoundError` or `UnknownDeploymentRolesError`.
        """
        ...

    def find_active_console(
        self, workspace_id: WorkspaceId, workspace_role: WorkspaceRole
    ) -> ActiveConsoleDeployment | None:
        """Return the active `console` deployment and the app role mapped to `workspace_role`, or None."""
        ...

    def has_enabled_console(self, workspace_id: WorkspaceId) -> bool: ...

    def ensure_playground(self, workspace_id: WorkspaceId, role_id: RoleId, *, default_code: str) -> PlaygroundTarget:
        """The role's app's `playground` deployment, created with `default_code` the first time.

        Concurrency: locks the app row, and the partial unique index `uq_deployments_app_playground` keeps
        one per app. Raises `RoleNotFoundError` when the role is not in `workspace_id`.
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
        workspace_role: WorkspaceRole,
    ) -> PrivateStandaloneTarget | None:
        """Return the enabled `standalone` deployment with `code` in `workspace_id`, or None."""
        ...


class AdminToolsAttachedError(DeploymentsError):
    """An app with admin tools cannot open a channel outside the Admin UI (spec P4-02, item 6)."""

    message = "This app has admin tools, so it stays in the Admin UI. Detach its admin tools first."


class ConsoleReservedError(DeploymentsError):
    """The Admin UI assistant is the Setup Agent; no other app gets a `console` deployment (spec P4-03, item 9)."""

    message = "The Admin UI assistant is the Setup Agent. Turn it on or off in the workspace settings."
