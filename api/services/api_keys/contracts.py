"""Records, ports, and errors of the API keys slice (headless `/v1` API)."""

from dataclasses import dataclass
from datetime import datetime
from typing import NewType, Protocol
from uuid import UUID

from enums.deployments import ApiKeyIdentityMode
from libs.caller import AppId, DeploymentId, WorkspaceId

ApiKeyId = NewType("ApiKeyId", UUID)


# ---------- records ----------


@dataclass(frozen=True, slots=True)
class ApiKeyRecord:
    """A key as the admin sees it: never the secret."""

    id: ApiKeyId
    deployment_id: DeploymentId
    name: str
    identity_mode: ApiKeyIdentityMode
    key_prefix: str
    created_at: datetime
    last_used_at: datetime | None


@dataclass(frozen=True, slots=True)
class CreatedApiKey:
    record: ApiKeyRecord
    secret: str
    """Shown once; only its prefix and SHA-256 digest are stored."""


@dataclass(frozen=True, slots=True)
class NewApiKey:
    name: str
    identity_mode: ApiKeyIdentityMode
    key_prefix: str
    key_hash: str


@dataclass(frozen=True, slots=True)
class ApiKeyPrincipal:
    """A valid key of an enabled `api` deployment, with what admission needs."""

    key_id: ApiKeyId
    workspace_id: WorkspaceId
    app_id: AppId
    deployment_id: DeploymentId
    identity_mode: ApiKeyIdentityMode
    last_used_at: datetime | None


# ---------- errors ----------


class ApiKeysError(Exception):
    """Base error of the API keys slice. `message` is safe to show to the caller."""

    message = "The API key request could not be completed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message


class InvalidApiKeyError(ApiKeysError):
    message = "The API key is missing, unknown, or revoked."


class ApiKeyNotFoundError(ApiKeysError):
    message = "This API key does not exist."


class InvalidApiKeySettingsError(ApiKeysError):
    message = "Give the key a name of 1 to 128 characters."


class ApiKeyLimitReachedError(ApiKeysError):
    message = "This deployment has reached the maximum number of API keys."


class IdentityModeMismatchError(ApiKeysError):
    message = "This key's identity mode does not accept this kind of user identity."


class InvalidUserTokenError(ApiKeysError):
    message = "The user token is missing or invalid."


class InvalidExternalUserIdError(ApiKeysError):
    message = "external_user_id must be 1 to 128 characters without control characters."


# ---------- ports ----------


class ApiKeyStore(Protocol):
    """Admin operations filter by `workspace_id`; resources outside it behave as missing."""

    def create(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, key: NewApiKey, *, max_keys: int
    ) -> ApiKeyRecord:
        """Raises `DeploymentNotFoundError`, `InvalidDeploymentKindError` (not an `api` deployment), or
        `ApiKeyLimitReachedError`."""
        ...

    def list_keys(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> list[ApiKeyRecord]:
        """Raises `DeploymentNotFoundError` or `InvalidDeploymentKindError`."""
        ...

    def delete(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, key_id: ApiKeyId) -> None:
        """Raises `ApiKeyNotFoundError`."""
        ...

    def find_by_hash(self, key_hash: str) -> ApiKeyPrincipal | None:
        """The key, if its deployment is an enabled `api` deployment."""
        ...

    def touch(self, key_id: ApiKeyId, now: datetime, older_than: datetime) -> None:
        """Set `last_used_at = now` unless it is already after `older_than`."""
        ...
