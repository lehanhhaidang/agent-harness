"""Records, ports, and errors of the providers slice.

A model plugin is described by a manifest (what the Admin UI shows and validates)
and implements `ModelPlugin`. Plugins never read settings or the database; they
receive validated, decrypted credentials.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import NewType, Protocol
from uuid import UUID

from enums.providers import FieldType, ProviderErrorKind
from libs.caller import WorkspaceId

CUSTOM_PROVIDER_PREFIX = "custom:"
"""Prefix for workspace-defined OpenAI-compatible provider identifiers (`custom:<slug>`)."""
CUSTOM_PROVIDER_NO_KEY = "not-needed"
"""Placeholder passed to the OpenAI SDK when a local endpoint requires no API key."""

MANAGED_PROVIDER = "harness"
"""Models the system admin lends to a workspace. Nothing in the workspace can change this provider."""
MANAGED_PROVIDER_LABEL = "Agent Harness"
WORKSPACE_REFERENCE = "workspace_id"
"""The only credential of the managed provider: it names the workspace and holds no key."""

CustomProviderId = NewType("CustomProviderId", UUID)

# ---------- manifests ----------


@dataclass(frozen=True, slots=True)
class FormField:
    """One configurable value. `options` is used only by `FieldType.SELECT`."""

    name: str
    label: str
    type: FieldType
    required: bool = False
    default: str | None = None
    placeholder: str | None = None
    help: str | None = None
    options: tuple[str, ...] = ()
    minimum: int | None = None
    maximum: int | None = None
    """Bounds of a `FieldType.NUMBER`."""
    is_address: bool = False
    """Decides where the secrets of the same form are sent. A stored secret is kept only while it does not change."""


@dataclass(frozen=True, slots=True)
class ModelPluginManifest:
    name: str
    label: str
    description: str
    credential_schema: tuple[FormField, ...]
    parameter_schema: tuple[FormField, ...] = field(default=())
    model_placeholder: str | None = None
    """Example model id shown in the Admin UI; the admin types the model id."""
    suggested_models: tuple[str, ...] = field(default=())
    """Active model ids offered in the searchable chat model combobox."""


@dataclass(frozen=True, slots=True)
class ConnectionCheck:
    ok: bool
    error_kind: ProviderErrorKind | None = None
    """None when `ok` is true."""
    message: str | None = None


# ---------- records ----------


CredentialValues = Mapping[str, str]


@dataclass(frozen=True, slots=True)
class ProviderSummary:
    manifest: ModelPluginManifest
    configured: bool
    is_custom: bool = False
    custom_id: CustomProviderId | None = None
    is_managed: bool = False
    """Lent by the system admin: read-only for the workspace."""
    embedding_models: tuple[str, ...] = ()
    rerank_models: tuple[str, ...] = ()
    """Aliases of the managed provider. Its chat models are the manifest's `suggested_models`."""


@dataclass(frozen=True, slots=True)
class CustomProviderRecord:
    id: CustomProviderId
    workspace_id: WorkspaceId
    slug: str
    label: str
    base_url: str
    encrypted_api_key: str | None
    models: tuple[str, ...]
    created_at: datetime
    updated_at: datetime

    @property
    def provider_name(self) -> str:
        return f"{CUSTOM_PROVIDER_PREFIX}{self.slug}"


@dataclass(frozen=True, slots=True)
class CustomProviderInput:
    label: str
    base_url: str
    models: tuple[str, ...] = ()
    api_key: str | None = None
    """When updating: None keeps the existing key, empty string clears it, non-empty replaces it."""


@dataclass(frozen=True, slots=True)
class CustomProviderSummary:
    id: CustomProviderId
    provider: str
    slug: str
    label: str
    base_url: str
    has_api_key: bool
    masked_api_key: str | None
    models: tuple[str, ...]
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class MaskedCredentials:
    """Credential values for display: secret fields are masked, others shown as stored."""

    provider: str
    values: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class ProviderModelOverrides:
    """Workspace-level model list adjustments for a built-in provider."""

    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()


# ---------- errors ----------


class ProvidersError(Exception):
    """Base error of the providers slice. `message` is safe to show to the admin."""

    message = "The request could not be completed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message


class UnknownProviderError(ProvidersError):
    message = "This provider is not installed."


class ProviderManagedError(ProvidersError):
    message = "This provider is managed by whoever runs this server."


class ModelNotAvailableError(ProvidersError):
    message = "This model is not available in this workspace."


class CredentialsNotConfiguredError(ProvidersError):
    message = "This provider has no saved credentials."


class InvalidCredentialsInputError(ProvidersError):
    message = "Some credential values are missing or invalid."


class SecretNeededForNewAddressError(ProvidersError):
    """A stored secret, seen only masked, would have been sent to an address it was not entered for."""

    message = "Enter the secret again: it is not sent to a new address."


class CustomProviderNotFoundError(ProvidersError):
    message = "This custom provider was not found."


class CustomProviderSlugTakenError(ProvidersError):
    message = "A custom provider with this name already exists."


# ---------- ports ----------


class ModelPlugin(Protocol):
    @property
    def manifest(self) -> ModelPluginManifest: ...

    def check_connection(self, credentials: CredentialValues, model: str) -> ConnectionCheck:
        """Make the smallest possible call with these credentials. Never raises for provider failures."""
        ...


class ModelPluginCatalog(Protocol):
    def all(self) -> list[ModelPlugin]: ...

    def get(self, name: str) -> ModelPlugin:
        """Raises `UnknownProviderError`."""
        ...


class CredentialCipher(Protocol):
    def encrypt(self, plaintext: str, context: str) -> str:
        """Authenticated encryption. `context` is bound to the ciphertext and must match on decrypt."""
        ...

    def decrypt(self, ciphertext: str, context: str) -> str:
        """Raises `ValueError` when the ciphertext was tampered with or the context differs."""
        ...


class CredentialStore(Protocol):
    def get(self, workspace_id: WorkspaceId, provider: str) -> str | None:
        """The encrypted payload, or None when the provider is not configured in this workspace."""
        ...

    def configured_providers(self, workspace_id: WorkspaceId) -> set[str]: ...

    def save(self, workspace_id: WorkspaceId, provider: str, encrypted: str) -> None:
        """Insert or replace (unique per workspace and provider)."""
        ...

    def delete(self, workspace_id: WorkspaceId, provider: str) -> None: ...


class ProviderModelOverrideStore(Protocol):
    def get_model_overrides(self, workspace_id: WorkspaceId, provider: str) -> ProviderModelOverrides: ...

    def save_model_overrides(self, workspace_id: WorkspaceId, provider: str, overrides: ProviderModelOverrides) -> None:
        """Persist added/removed model IDs for a configured built-in provider."""
        ...


class CustomProviderStore(Protocol):
    def list(self, workspace_id: WorkspaceId) -> list[CustomProviderRecord]: ...

    def get(self, workspace_id: WorkspaceId, provider_id: CustomProviderId) -> CustomProviderRecord:
        """Raises `CustomProviderNotFoundError`."""
        ...

    def get_by_slug(self, workspace_id: WorkspaceId, slug: str) -> CustomProviderRecord | None: ...

    def create(  # noqa: PLR0913 - mirrors columns of a new custom provider row
        self,
        workspace_id: WorkspaceId,
        *,
        provider_id: CustomProviderId,
        slug: str,
        label: str,
        base_url: str,
        encrypted_api_key: str | None,
        models: tuple[str, ...],
    ) -> CustomProviderRecord:
        """Raises `CustomProviderSlugTakenError`."""
        ...

    def update(  # noqa: PLR0913 - mirrors editable columns of a custom provider row
        self,
        workspace_id: WorkspaceId,
        provider_id: CustomProviderId,
        *,
        label: str,
        base_url: str,
        encrypted_api_key: str | None,
        models: tuple[str, ...],
    ) -> CustomProviderRecord:
        """Raises `CustomProviderNotFoundError`."""
        ...

    def delete(self, workspace_id: WorkspaceId, provider_id: CustomProviderId) -> None:
        """Raises `CustomProviderNotFoundError`."""
        ...
