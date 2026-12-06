"""Records, ports, and errors of the deployments slice."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, NewType, Protocol
from uuid import UUID

from enums.deployments import DeploymentKind, KeySource, RoleMatchMode, TokenFailureReason
from libs.caller import AppId, DeploymentId, RoleId, WorkspaceId

SigningKeyId = NewType("SigningKeyId", UUID)

# ---------- records ----------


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
