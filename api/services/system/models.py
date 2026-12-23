"""The system admin's provider keys and the models they lend to each workspace."""

import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime

from enums.providers import EmbeddingPurpose, ManagedModelKind, ManagedModelUseKind, ProviderErrorKind
from libs.caller import AdminCaller, WorkspaceId
from services.embeddings.contracts import EmbeddingError, EmbeddingPluginCatalog
from services.managed_models.contracts import (
    ManagedModelId,
    ManagedModelRecord,
    ModelTokens,
    ModelUpstream,
    MonthlyTokens,
    NewManagedModel,
    SystemCredentialId,
    SystemCredentialRecord,
    SystemModelStore,
)
from services.managed_models.service import credential_context, month_of
from services.providers.contracts import (
    MANAGED_PROVIDER,
    ConnectionCheck,
    CredentialCipher,
    InvalidCredentialsInputError,
    ModelPluginCatalog,
    ModelPluginManifest,
)
from services.providers.credentials import mask_values, merge_and_validate
from services.retrieval.contracts import RerankError, RerankPluginCatalog
from services.system.contracts import (
    ManagedModelInUseError,
    ManagedModelNotFoundError,
    ManagedNameReservedError,
    UnsupportedModelKindError,
    WorkspaceNotFoundError,
)

logger = logging.getLogger(__name__)

CHECK_TEXT = "ok"


@dataclass(frozen=True, slots=True)
class SystemCredentialView:
    id: SystemCredentialId
    provider: str
    label: str
    values: Mapping[str, str]
    """Secrets are masked."""
    models: int


@dataclass(frozen=True, slots=True)
class WorkspaceModelsView:
    workspace_name: str
    models: list[ManagedModelRecord]
    tokens: MonthlyTokens
    usage: list[ModelTokens]


@dataclass(frozen=True, slots=True)
class ModelPlugins:
    """The installed plugins of every kind, by provider name."""

    chat: ModelPluginCatalog
    embedding: EmbeddingPluginCatalog
    rerank: RerankPluginCatalog


@dataclass(frozen=True, slots=True)
class SystemModelService:
    """Callers must already be admitted as the system admin.

    Invariants: keys are stored encrypted and never returned unmasked; an embedding model a knowledge base uses
    keeps its real model, since vectors of two models cannot be compared.
    """

    plugins: ModelPlugins
    store: SystemModelStore
    cipher: CredentialCipher
    clock: Callable[[], datetime]
    new_id: Callable[[], SystemCredentialId]

    # ---------- keys ----------

    def provider_types(self) -> list[ModelPluginManifest]:
        return [p.manifest for p in self.plugins.chat.all() if p.manifest.name != MANAGED_PROVIDER]

    def credentials(self) -> list[SystemCredentialView]:
        return [self._view(record) for record in self.store.credentials()]

    def create_credential(self, provider: str, label: str, submitted: Mapping[str, str]) -> SystemCredentialView:
        """Raises `UnknownProviderError`, `InvalidCredentialsInputError`, or `NameTakenError`."""
        if provider == MANAGED_PROVIDER:
            raise InvalidCredentialsInputError("Choose the provider the key belongs to.")
        schema = self.plugins.chat.get(provider).manifest.credential_schema
        values = merge_and_validate(schema, submitted, None)
        return self._save(self.new_id(), provider, label, values)

    def update_credential(
        self, credential_id: SystemCredentialId, label: str, submitted: Mapping[str, str]
    ) -> SystemCredentialView:
        """A masked secret keeps the stored one. Works for every model that uses the key from its next call."""
        record = self.store.credential(credential_id)
        schema = self.plugins.chat.get(record.provider).manifest.credential_schema
        values = merge_and_validate(schema, submitted, self._values(record))
        return self._save(credential_id, record.provider, label, values)

    def delete_credential(self, credential_id: SystemCredentialId) -> None:
        self.store.delete_credential(credential_id)

    def check(self, credential_id: SystemCredentialId, kind: ManagedModelKind, model: str) -> ConnectionCheck:
        """One small call with the key. Never raises for provider failures."""
        record = self.store.credential(credential_id)
        self._require_kind(record.provider, kind)
        values, model = self._values(record), model.strip()
        if kind is ManagedModelKind.CHAT:
            return self.plugins.chat.get(record.provider).check_connection(values, model)
        try:
            if kind is ManagedModelKind.EMBEDDING and (embedder := self.plugins.embedding.find(record.provider)):
                embedder.embed(values, model, [CHECK_TEXT], EmbeddingPurpose.QUERY)
            elif reranker := self.plugins.rerank.find(record.provider):
                reranker.rerank(values, model, CHECK_TEXT, [CHECK_TEXT], 1)
        except EmbeddingError as error:
            return ConnectionCheck(ok=False, error_kind=error.kind, message=error.message)
        except RerankError as error:
            return ConnectionCheck(ok=False, error_kind=ProviderErrorKind.UNAVAILABLE, message=str(error))
        return ConnectionCheck(ok=True)

    # ---------- a workspace's models ----------

    def workspace(self, workspace_id: WorkspaceId) -> WorkspaceModelsView:
        """Raises `WorkspaceNotFoundError`."""
        name = self._require_workspace(workspace_id)
        month = month_of(self.clock())
        return WorkspaceModelsView(
            name,
            self.store.models(workspace_id),
            self.store.tokens(workspace_id, month),
            self.store.usage(workspace_id, month),
        )

    def add_model(self, workspace_id: WorkspaceId, model: NewManagedModel) -> WorkspaceModelsView:
        """Raises `NameTakenError`, `ManagedNameReservedError`, `UnsupportedModelKindError`, or
        `SystemCredentialNotFoundError`."""
        self._require_workspace(workspace_id)
        self._require_kind(self.store.credential(model.upstream.credential_id).provider, model.kind)
        if model.kind is ManagedModelKind.EMBEDDING:
            # Left from a forced removal: its vectors came from the model that was behind the name then.
            uses = self.store.uses(workspace_id, model.alias)
            if any(use.kind is ManagedModelUseKind.KNOWLEDGE_BASE for use in uses):
                raise ManagedNameReservedError
        self.store.add_model(workspace_id, model)
        return self.workspace(workspace_id)

    def change_model(
        self, workspace_id: WorkspaceId, model_id: ManagedModelId, upstream: ModelUpstream
    ) -> WorkspaceModelsView:
        """Agents keep their choice and use the new model from their next call.

        Raises `ManagedModelInUseError` for an embedding model that a knowledge base uses.
        """
        current = self._model(workspace_id, model_id)
        provider = self.store.credential(upstream.credential_id).provider
        self._require_kind(provider, current.kind)
        same = (provider, upstream.model) == (current.provider, current.upstream_model)
        if current.kind is ManagedModelKind.EMBEDDING and not same:
            uses = self.store.uses(workspace_id, current.alias)
            if uses:
                raise ManagedModelInUseError(uses)
        self.store.change_upstream(workspace_id, model_id, upstream)
        return self.workspace(workspace_id)

    def remove_model(self, workspace_id: WorkspaceId, model_id: ManagedModelId, *, force: bool) -> None:
        """Raises `ManagedModelInUseError` naming what uses it unless `force`; those stop until they get another."""
        current = self._model(workspace_id, model_id)
        uses = self.store.uses(workspace_id, current.alias)
        if uses and not force:
            raise ManagedModelInUseError(uses)
        self.store.remove_model(workspace_id, model_id)

    def set_token_limit(
        self, caller: AdminCaller, workspace_id: WorkspaceId, monthly_tokens: int | None
    ) -> WorkspaceModelsView:
        """`None` removes the limit."""
        self._require_workspace(workspace_id)
        self.store.set_token_limit(workspace_id, monthly_tokens)
        logger.info("Monthly tokens of workspace %s set to %s by %s", workspace_id, monthly_tokens, caller.account_id)
        return self.workspace(workspace_id)

    # ---------- helpers ----------

    def _model(self, workspace_id: WorkspaceId, model_id: ManagedModelId) -> ManagedModelRecord:
        found = next((m for m in self.store.models(workspace_id) if m.id == model_id), None)
        if found is None:
            raise ManagedModelNotFoundError
        return found

    def _require_workspace(self, workspace_id: WorkspaceId) -> str:
        name = self.store.workspace_name(workspace_id)
        if name is None:
            raise WorkspaceNotFoundError
        return name

    def _require_kind(self, provider: str, kind: ManagedModelKind) -> None:
        plugin: object | None = object()
        if kind is ManagedModelKind.EMBEDDING:
            plugin = self.plugins.embedding.find(provider)
        elif kind is ManagedModelKind.RERANK:
            plugin = self.plugins.rerank.find(provider)
        if plugin is None:
            raise UnsupportedModelKindError

    def _values(self, record: SystemCredentialRecord) -> dict[str, str]:
        return json.loads(self.cipher.decrypt(record.encrypted_values, credential_context(record.id)))

    def _save(
        self, credential_id: SystemCredentialId, provider: str, label: str, values: Mapping[str, str]
    ) -> SystemCredentialView:
        encrypted = self.cipher.encrypt(json.dumps(dict(values)), credential_context(credential_id))
        self.store.save_credential(SystemCredentialRecord(credential_id, provider, label.strip(), encrypted))
        return self._view(self.store.credential(credential_id))

    def _view(self, record: SystemCredentialRecord) -> SystemCredentialView:
        schema = self.plugins.chat.get(record.provider).manifest.credential_schema
        return SystemCredentialView(
            record.id, record.provider, record.label, mask_values(schema, self._values(record)), record.models
        )
