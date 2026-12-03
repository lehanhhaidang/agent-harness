"""Provider use cases: list plugins, manage encrypted credentials, check connections."""

import json
from collections.abc import Mapping
from dataclasses import dataclass

from libs.caller import AdminCaller, WorkspaceId
from services.providers.contracts import (
    ConnectionCheck,
    CredentialCipher,
    CredentialsNotConfiguredError,
    CredentialStore,
    CredentialValues,
    MaskedCredentials,
    ModelPluginCatalog,
    ProviderSummary,
)
from services.providers.credentials import mask_values, merge_and_validate


@dataclass(frozen=True, slots=True)
class ProviderService:
    """Every admin (owner or admin) may manage providers.

    Invariants:
    - Credentials are stored encrypted, bound to their workspace and provider, and never returned unmasked.
    - Stored values always satisfy the plugin's credential schema.
    """

    catalog: ModelPluginCatalog
    store: CredentialStore
    cipher: CredentialCipher

    def list(self, caller: AdminCaller) -> list[ProviderSummary]:
        configured = self.store.configured_providers(caller.workspace_id)
        return [
            ProviderSummary(manifest=p.manifest, configured=p.manifest.name in configured) for p in self.catalog.all()
        ]

    def get_credentials(self, caller: AdminCaller, provider: str) -> MaskedCredentials:
        """Raises `UnknownProviderError` or `CredentialsNotConfiguredError`."""
        plugin = self.catalog.get(provider)
        values = self._load(caller.workspace_id, provider)
        if values is None:
            raise CredentialsNotConfiguredError
        return MaskedCredentials(provider=provider, values=mask_values(plugin.manifest.credential_schema, values))

    def save_credentials(self, caller: AdminCaller, provider: str, submitted: Mapping[str, str]) -> MaskedCredentials:
        """Validate, keep stored secrets that were echoed masked, encrypt, store.

        Raises `InvalidCredentialsInputError`.
        """
        schema = self.catalog.get(provider).manifest.credential_schema
        values = merge_and_validate(schema, submitted, self._load(caller.workspace_id, provider))
        encrypted = self.cipher.encrypt(json.dumps(values), _context(caller.workspace_id, provider))
        self.store.save(caller.workspace_id, provider, encrypted)
        return MaskedCredentials(provider=provider, values=mask_values(schema, values))

    def delete_credentials(self, caller: AdminCaller, provider: str) -> None:
        self.catalog.get(provider)
        self.store.delete(caller.workspace_id, provider)

    def check_connection(
        self, caller: AdminCaller, provider: str, model: str, submitted: Mapping[str, str] | None = None
    ) -> ConnectionCheck:
        """Check unsaved values when `submitted` is given (masked secrets resolve to stored ones), else stored ones."""
        plugin = self.catalog.get(provider)
        existing = self._load(caller.workspace_id, provider)
        if submitted is not None:
            values = merge_and_validate(plugin.manifest.credential_schema, submitted, existing)
        elif existing is not None:
            values = dict(existing)
        else:
            raise CredentialsNotConfiguredError
        return plugin.check_connection(values, model.strip())

    def configured_providers(self, workspace_id: WorkspaceId) -> set[str]:
        """Names of providers with saved credentials in the workspace."""
        return self.store.configured_providers(workspace_id)

    def decrypted_credentials(self, workspace_id: WorkspaceId, provider: str) -> CredentialValues | None:
        """For other slices running a model on behalf of the workspace; never expose the result to a client."""
        return self._load(workspace_id, provider)

    def _load(self, workspace_id: WorkspaceId, provider: str) -> CredentialValues | None:
        encrypted = self.store.get(workspace_id, provider)
        if encrypted is None:
            return None
        decoded = json.loads(self.cipher.decrypt(encrypted, _context(workspace_id, provider)))
        return {str(k): str(v) for k, v in decoded.items()}


def _context(workspace_id: WorkspaceId, provider: str) -> str:
    return f"provider-credentials:{workspace_id}:{provider}"
