"""Provider use cases: list plugins, manage encrypted credentials, custom providers, and connection checks."""

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from urllib.parse import urlparse
from uuid import uuid4

from enums.providers import ManagedModelKind
from libs.caller import AdminCaller, WorkspaceId
from services.managed_models.contracts import ManagedModelNames, require_lent
from services.providers.contracts import (
    CUSTOM_PROVIDER_NO_KEY,
    CUSTOM_PROVIDER_PREFIX,
    MANAGED_PROVIDER,
    WORKSPACE_REFERENCE,
    ConnectionCheck,
    CredentialCipher,
    CredentialsNotConfiguredError,
    CredentialStore,
    CredentialValues,
    CustomProviderId,
    CustomProviderInput,
    CustomProviderNotFoundError,
    CustomProviderRecord,
    CustomProviderStore,
    CustomProviderSummary,
    InvalidCredentialsInputError,
    MaskedCredentials,
    ModelPluginCatalog,
    ModelPluginManifest,
    ProviderManagedError,
    ProviderModelOverrides,
    ProviderModelOverrideStore,
    ProviderSummary,
    SecretNeededForNewAddressError,
    UnknownProviderError,
)
from services.providers.credentials import mask_secret, mask_values, merge_and_validate, same_address

CUSTOM_SLUG_MAX = 48
CUSTOM_LABEL_MAX = 120
CUSTOM_URL_MAX = 2048
CUSTOM_MODEL_MAX = 200
_NON_SLUG = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True, slots=True)
class ProviderService:
    """Every admin (owner or admin) may manage providers.

    Invariants:
    - Credentials are stored encrypted, bound to their workspace and provider, and never returned unmasked.
    - A stored secret is sent only to the address it was entered for (`SecretNeededForNewAddressError`).
    - Stored values always satisfy the plugin's credential schema.
    - The managed provider lists what the system admin lends and cannot be changed here.
    - Custom providers are exposed as `custom:<slug>` and scoped strictly to `workspace_id`.
    """

    catalog: ModelPluginCatalog
    store: CredentialStore
    cipher: CredentialCipher
    custom: CustomProviderStore | None = None
    model_overrides: ProviderModelOverrideStore | None = None
    managed: ManagedModelNames | None = None

    def list(self, caller: AdminCaller) -> list[ProviderSummary]:
        configured = self.store.configured_providers(caller.workspace_id)
        summaries: list[ProviderSummary] = []
        for plugin in self.catalog.all():
            manifest = plugin.manifest
            if manifest.name == MANAGED_PROVIDER:
                if lent := self._lent(caller.workspace_id, manifest):
                    summaries.insert(0, lent)
                continue
            is_configured = manifest.name in configured
            if is_configured and self.model_overrides is not None:
                overrides = self.model_overrides.get_model_overrides(caller.workspace_id, manifest.name)
                manifest = replace(manifest, suggested_models=_merge_models(manifest.suggested_models, overrides))
            summaries.append(ProviderSummary(manifest=manifest, configured=is_configured))
        if self.custom is not None:
            for item in self.custom.list(caller.workspace_id):
                summaries.append(_custom_provider_summary(item))
        return summaries

    def add_model(self, caller: AdminCaller, provider: str, model: str) -> tuple[str, ...]:
        """Save `model` into the workspace's model list for a built-in or custom provider."""
        _refuse_managed(provider)
        cleaned = _clean_model_id(model)
        if provider.startswith(CUSTOM_PROVIDER_PREFIX):
            store = self._require_custom()
            item = self._get_custom_by_name(caller.workspace_id, provider)
            models = item.models if cleaned in item.models else (*item.models, cleaned)
            if models != item.models:
                store.update(
                    caller.workspace_id,
                    item.id,
                    label=item.label,
                    base_url=item.base_url,
                    encrypted_api_key=item.encrypted_api_key,
                    models=models,
                )
            return models
        plugin = self.catalog.get(provider)
        if provider not in self.store.configured_providers(caller.workspace_id):
            raise CredentialsNotConfiguredError
        if self.model_overrides is None:
            return plugin.manifest.suggested_models
        overrides = self.model_overrides.get_model_overrides(caller.workspace_id, provider)
        removed = tuple(m for m in overrides.removed if m != cleaned)
        added = (
            overrides.added
            if cleaned in plugin.manifest.suggested_models or cleaned in overrides.added
            else (*overrides.added, cleaned)
        )
        updated = ProviderModelOverrides(added=added, removed=removed)
        self.model_overrides.save_model_overrides(caller.workspace_id, provider, updated)
        return _merge_models(plugin.manifest.suggested_models, updated)

    def remove_model(self, caller: AdminCaller, provider: str, model: str) -> tuple[str, ...]:
        """Remove `model` from the workspace's model list for a built-in or custom provider."""
        _refuse_managed(provider)
        cleaned = model.strip()
        if provider.startswith(CUSTOM_PROVIDER_PREFIX):
            store = self._require_custom()
            item = self._get_custom_by_name(caller.workspace_id, provider)
            models = tuple(m for m in item.models if m != cleaned)
            if models != item.models:
                store.update(
                    caller.workspace_id,
                    item.id,
                    label=item.label,
                    base_url=item.base_url,
                    encrypted_api_key=item.encrypted_api_key,
                    models=models,
                )
            return models
        plugin = self.catalog.get(provider)
        if provider not in self.store.configured_providers(caller.workspace_id):
            raise CredentialsNotConfiguredError
        if self.model_overrides is None:
            return plugin.manifest.suggested_models
        overrides = self.model_overrides.get_model_overrides(caller.workspace_id, provider)
        added = tuple(m for m in overrides.added if m != cleaned)
        removed = (
            (*overrides.removed, cleaned)
            if cleaned in plugin.manifest.suggested_models and cleaned not in overrides.removed
            else overrides.removed
        )
        updated = ProviderModelOverrides(added=added, removed=removed)
        self.model_overrides.save_model_overrides(caller.workspace_id, provider, updated)
        return _merge_models(plugin.manifest.suggested_models, updated)

    def get_credentials(self, caller: AdminCaller, provider: str) -> MaskedCredentials:
        """Raises `UnknownProviderError`, `ProviderManagedError`, or `CredentialsNotConfiguredError`."""
        _refuse_managed(provider)
        plugin = self.catalog.get(provider)
        values = self._load(caller.workspace_id, provider)
        if values is None:
            raise CredentialsNotConfiguredError
        return MaskedCredentials(provider=provider, values=mask_values(plugin.manifest.credential_schema, values))

    def save_credentials(self, caller: AdminCaller, provider: str, submitted: Mapping[str, str]) -> MaskedCredentials:
        """Validate, keep stored secrets that were echoed masked, encrypt, store.

        Raises `InvalidCredentialsInputError` or `ProviderManagedError`.
        """
        _refuse_managed(provider)
        schema = self.catalog.get(provider).manifest.credential_schema
        values = merge_and_validate(schema, submitted, self._load(caller.workspace_id, provider))
        encrypted = self.cipher.encrypt(json.dumps(values), _context(caller.workspace_id, provider))
        self.store.save(caller.workspace_id, provider, encrypted)
        return MaskedCredentials(provider=provider, values=mask_values(schema, values))

    def delete_credentials(self, caller: AdminCaller, provider: str) -> None:
        _refuse_managed(provider)
        self.catalog.get(provider)
        self.store.delete(caller.workspace_id, provider)

    def check_connection(
        self, caller: AdminCaller, provider: str, model: str, submitted: Mapping[str, str] | None = None
    ) -> ConnectionCheck:
        """Check unsaved values when `submitted` is given (masked secrets resolve to stored ones), else stored ones."""
        if provider.startswith(CUSTOM_PROVIDER_PREFIX):
            item = self._get_custom_by_name(caller.workspace_id, provider)
            return self._check_custom_record(item, model)
        plugin = self.catalog.get(provider)
        if submitted is not None:
            _refuse_managed(provider)
        existing = self.decrypted_credentials(caller.workspace_id, provider)
        if submitted is not None:
            values = merge_and_validate(plugin.manifest.credential_schema, submitted, existing)
        elif existing is not None:
            values = dict(existing)
        else:
            raise CredentialsNotConfiguredError
        return plugin.check_connection(values, model.strip())

    def configured_providers(self, workspace_id: WorkspaceId) -> set[str]:
        """Names of providers a chat model can run on: with saved credentials, custom, or lent."""
        configured = set(self.store.configured_providers(workspace_id))
        if self.custom is not None:
            configured.update(item.provider_name for item in self.custom.list(workspace_id))
        if self.managed is not None and self.managed.names(workspace_id, ManagedModelKind.CHAT):
            configured.add(MANAGED_PROVIDER)
        return configured

    def require_model(self, workspace_id: WorkspaceId, provider: str | None, model: str | None) -> None:
        """Raises `ModelNotAvailableError` for a chat model of the managed provider that is not lent."""
        require_lent(self.managed, workspace_id, ManagedModelKind.CHAT, (provider, model))

    def decrypted_credentials(self, workspace_id: WorkspaceId, provider: str) -> CredentialValues | None:
        """For other slices running a model on behalf of the workspace; never expose the result to a client."""
        if provider.startswith(CUSTOM_PROVIDER_PREFIX):
            item = self._find_custom_by_name(workspace_id, provider)
            if item is None:
                return None
            return self._custom_credentials(item)
        if provider == MANAGED_PROVIDER:
            return {WORKSPACE_REFERENCE: str(workspace_id)}
        return self._load(workspace_id, provider)

    def _lent(self, workspace_id: WorkspaceId, manifest: ModelPluginManifest) -> ProviderSummary | None:
        if self.managed is None:
            return None
        chat, embedding, rerank = (
            self.managed.names(workspace_id, kind)
            for kind in (ManagedModelKind.CHAT, ManagedModelKind.EMBEDDING, ManagedModelKind.RERANK)
        )
        if not (chat or embedding or rerank):
            return None
        manifest = replace(manifest, suggested_models=chat, model_placeholder=chat[0] if chat else None)
        return ProviderSummary(
            manifest, configured=bool(chat), is_managed=True, embedding_models=embedding, rerank_models=rerank
        )

    # ---------- custom providers ----------

    def list_custom(self, caller: AdminCaller) -> Sequence[CustomProviderSummary]:
        if self.custom is None:
            return []
        return [self._to_custom_summary(item) for item in self.custom.list(caller.workspace_id)]

    def create_custom(self, caller: AdminCaller, data: CustomProviderInput) -> CustomProviderSummary:
        store = self._require_custom()
        label, base_url, models = _validate_custom(data)
        slug = _slugify(label)
        provider_id = CustomProviderId(uuid4())
        api_key = (data.api_key or "").strip()
        encrypted = self.cipher.encrypt(api_key, _custom_context(caller.workspace_id, provider_id)) if api_key else None
        created = store.create(
            caller.workspace_id,
            provider_id=provider_id,
            slug=slug,
            label=label,
            base_url=base_url,
            encrypted_api_key=encrypted,
            models=models,
        )
        return self._to_custom_summary(created)

    def update_custom(
        self, caller: AdminCaller, provider_id: CustomProviderId, data: CustomProviderInput
    ) -> CustomProviderSummary:
        store = self._require_custom()
        current = store.get(caller.workspace_id, provider_id)
        label, base_url, models = _validate_custom(data)
        self._require_same_address(current, base_url, data.api_key)
        encrypted = current.encrypted_api_key
        if data.api_key is not None:
            cleaned = data.api_key.strip()
            if not cleaned:
                encrypted = None
            elif not _is_masked_echo(cleaned, current, self.cipher):
                encrypted = self.cipher.encrypt(cleaned, _custom_context(caller.workspace_id, provider_id))
        updated = store.update(
            caller.workspace_id,
            provider_id,
            label=label,
            base_url=base_url,
            encrypted_api_key=encrypted,
            models=models,
        )
        return self._to_custom_summary(updated)

    def delete_custom(self, caller: AdminCaller, provider_id: CustomProviderId) -> None:
        self._require_custom().delete(caller.workspace_id, provider_id)

    def check_custom(
        self,
        caller: AdminCaller,
        provider_id: CustomProviderId,
        model: str,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
    ) -> ConnectionCheck:
        item = self._require_custom().get(caller.workspace_id, provider_id)
        resolved_url = _validate_base_url(base_url) if base_url is not None else item.base_url
        self._require_same_address(item, resolved_url, api_key)
        if api_key is not None and api_key.strip():
            candidate = api_key.strip()
            resolved_key = (
                self._decrypt_custom_key(item) if _is_masked_echo(candidate, item, self.cipher) else candidate
            )
        elif api_key is not None:
            resolved_key = None
        else:
            resolved_key = self._decrypt_custom_key(item)
        plugin = self.catalog.get("openai")
        creds = {"api_key": resolved_key or CUSTOM_PROVIDER_NO_KEY, "base_url": resolved_url}
        return plugin.check_connection(creds, model.strip())

    def _require_same_address(self, current: CustomProviderRecord, base_url: str, api_key: str | None) -> None:
        """Raises `SecretNeededForNewAddressError` when the stored key would go to another address."""
        keeps = api_key is None or _is_masked_echo(api_key.strip(), current, self.cipher)
        if current.encrypted_api_key and keeps and not same_address(base_url, current.base_url):
            raise SecretNeededForNewAddressError

    def _require_custom(self) -> CustomProviderStore:
        if self.custom is None:
            raise CustomProviderNotFoundError
        return self.custom

    def _find_custom_by_name(self, workspace_id: WorkspaceId, provider: str) -> CustomProviderRecord | None:
        if self.custom is None:
            return None
        slug = provider.removeprefix(CUSTOM_PROVIDER_PREFIX)
        return self.custom.get_by_slug(workspace_id, slug)

    def _get_custom_by_name(self, workspace_id: WorkspaceId, provider: str) -> CustomProviderRecord:
        item = self._find_custom_by_name(workspace_id, provider)
        if item is None:
            raise UnknownProviderError
        return item

    def _decrypt_custom_key(self, item: CustomProviderRecord) -> str | None:
        if not item.encrypted_api_key:
            return None
        return self.cipher.decrypt(item.encrypted_api_key, _custom_context(item.workspace_id, item.id))

    def _custom_credentials(self, item: CustomProviderRecord) -> CredentialValues:
        key = self._decrypt_custom_key(item)
        return {"api_key": key or CUSTOM_PROVIDER_NO_KEY, "base_url": item.base_url}

    def _check_custom_record(self, item: CustomProviderRecord, model: str) -> ConnectionCheck:
        plugin = self.catalog.get("openai")
        return plugin.check_connection(self._custom_credentials(item), model.strip())

    def _to_custom_summary(self, item: CustomProviderRecord) -> CustomProviderSummary:
        decrypted = self._decrypt_custom_key(item)
        return CustomProviderSummary(
            id=item.id,
            provider=item.provider_name,
            slug=item.slug,
            label=item.label,
            base_url=item.base_url,
            has_api_key=bool(decrypted),
            masked_api_key=mask_secret(decrypted) if decrypted else None,
            models=item.models,
            created_at=item.created_at,
            updated_at=item.updated_at,
        )

    def _load(self, workspace_id: WorkspaceId, provider: str) -> CredentialValues | None:
        encrypted = self.store.get(workspace_id, provider)
        if encrypted is None:
            return None
        decoded = json.loads(self.cipher.decrypt(encrypted, _context(workspace_id, provider)))
        return {str(k): str(v) for k, v in decoded.items()}


def _refuse_managed(provider: str) -> None:
    if provider == MANAGED_PROVIDER:
        raise ProviderManagedError


def _context(workspace_id: WorkspaceId, provider: str) -> str:
    return f"provider-credentials:{workspace_id}:{provider}"


def _custom_context(workspace_id: WorkspaceId, provider_id: CustomProviderId) -> str:
    return f"custom-provider:{workspace_id}:{provider_id}"


def _custom_provider_summary(item: CustomProviderRecord) -> ProviderSummary:
    return ProviderSummary(
        manifest=ModelPluginManifest(
            name=item.provider_name,
            label=item.label,
            description=f"Custom OpenAI-compatible endpoint ({item.base_url}).",
            credential_schema=(),
            model_placeholder=item.models[0] if item.models else None,
            suggested_models=item.models,
        ),
        configured=True,
        is_custom=True,
        custom_id=item.id,
    )


def _validate_custom(data: CustomProviderInput) -> tuple[str, str, tuple[str, ...]]:
    label = data.label.strip()
    if not 0 < len(label) <= CUSTOM_LABEL_MAX:
        raise InvalidCredentialsInputError(f"Name must be 1 to {CUSTOM_LABEL_MAX} characters.")
    base_url = _validate_base_url(data.base_url)
    cleaned_models: list[str] = []
    seen: set[str] = set()
    for raw in data.models:
        model = raw.strip()
        if not model or model in seen:
            continue
        if len(model) > CUSTOM_MODEL_MAX:
            raise InvalidCredentialsInputError(f"Model id must be at most {CUSTOM_MODEL_MAX} characters.")
        seen.add(model)
        cleaned_models.append(model)
    return label, base_url, tuple(cleaned_models)


def _clean_model_id(raw: str) -> str:
    model = raw.strip()
    if not model or len(model) > CUSTOM_MODEL_MAX:
        raise InvalidCredentialsInputError(f"Model id must be 1 to {CUSTOM_MODEL_MAX} characters.")
    return model


def _merge_models(base: tuple[str, ...], overrides: ProviderModelOverrides) -> tuple[str, ...]:
    removed = set(overrides.removed)
    merged: list[str] = [m for m in base if m not in removed]
    seen = set(merged)
    for model in overrides.added:
        if model not in seen and model not in removed:
            seen.add(model)
            merged.append(model)
    return tuple(merged)


def _validate_base_url(raw: str) -> str:
    url = raw.strip().rstrip("/")
    parsed = urlparse(url)
    if len(url) > CUSTOM_URL_MAX or parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise InvalidCredentialsInputError("Base URL must be a valid http:// or https:// address.")
    return url


def _slugify(label: str) -> str:
    slug = _NON_SLUG.sub("-", label.lower()).strip("-")[:CUSTOM_SLUG_MAX].strip("-")
    if not slug:
        return f"endpoint-{uuid4().hex[:8]}"
    return slug


def _is_masked_echo(candidate: str, current: CustomProviderRecord, cipher: CredentialCipher) -> bool:
    if not current.encrypted_api_key:
        return False
    stored = cipher.decrypt(current.encrypted_api_key, _custom_context(current.workspace_id, current.id))
    return candidate == mask_secret(stored)
