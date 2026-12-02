"""Records, ports, and errors of the providers slice.

A model plugin is described by a manifest (what the Admin UI shows and validates)
and implements `ModelPlugin`. Plugins never read settings or the database; they
receive validated, decrypted credentials.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol

from enums.providers import FieldType, ProviderErrorKind
from libs.caller import WorkspaceId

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


@dataclass(frozen=True, slots=True)
class ModelPluginManifest:
    name: str
    label: str
    description: str
    credential_schema: tuple[FormField, ...]
    parameter_schema: tuple[FormField, ...] = field(default=())
    model_placeholder: str | None = None
    """Example model id shown in the Admin UI; the admin types the model id."""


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


@dataclass(frozen=True, slots=True)
class MaskedCredentials:
    """Credential values for display: secret fields are masked, others shown as stored."""

    provider: str
    values: Mapping[str, str]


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


class CredentialsNotConfiguredError(ProvidersError):
    message = "This provider has no saved credentials."


class InvalidCredentialsInputError(ProvidersError):
    message = "Some credential values are missing or invalid."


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
