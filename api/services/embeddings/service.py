"""Embedding texts for a workspace, with caching and usage records.

Documents: every text is looked up in the workspace's document cache first; only misses are
sent, in batches within the plugin's limits, and each billed call is recorded. Queries: a
short-lived cache keeps repeated questions free.

Invariants:
- Returned vectors are unit length and in input order; an unusable vector from the provider
  fails the call instead of being dropped, so no text is ever paired with another's vector.
- Usage is recorded for every call that reached the provider, and only for those.
"""

import hashlib
import math
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from enums.providers import EmbeddingAvailability, EmbeddingPurpose, ProviderErrorKind
from libs.caller import AdminCaller, WorkspaceId
from services.embeddings.contracts import (
    DocumentEmbeddingCache,
    EmbeddedTexts,
    EmbeddingCheck,
    EmbeddingCredentials,
    EmbeddingError,
    EmbeddingPlugin,
    EmbeddingPluginCatalog,
    EmbeddingProviderSummary,
    EmbeddingUnavailableError,
    EmbeddingUsageLedger,
    QueryEmbeddingCache,
    UsageEntry,
    Vector,
)

CHECK_TEXT = "ok"


def text_hash(text: str) -> str:
    """SHA-256 of the UTF-8 text, hex. Callers normalize text (NFC) before hashing."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalized(vector: Sequence[float]) -> Vector:
    """Scale to unit length. Raises `EmbeddingError` for an empty, zero, or non-finite vector."""
    norm = math.sqrt(math.fsum(x * x for x in vector))
    if not vector or not math.isfinite(norm) or norm == 0.0:
        raise EmbeddingError(ProviderErrorKind.UNAVAILABLE, "The provider returned an unusable embedding.")
    return tuple(x / norm for x in vector)


def batches(texts: Sequence[str], max_inputs: int, max_chars: int) -> list[list[int]]:
    """Group indexes of `texts` so each group has at most `max_inputs` texts and `max_chars` characters.

    A single text longer than `max_chars` gets a group of its own; the provider decides whether it fits.
    """
    groups: list[list[int]] = []
    current: list[int] = []
    size = 0
    for index, text in enumerate(texts):
        if current and (len(current) >= max_inputs or size + len(text) > max_chars):
            groups.append(current)
            current, size = [], 0
        current.append(index)
        size += len(text)
    if current:
        groups.append(current)
    return groups


@dataclass(frozen=True, slots=True)
class EmbeddingService:
    plugins: EmbeddingPluginCatalog
    credentials: EmbeddingCredentials
    documents: DocumentEmbeddingCache
    queries: QueryEmbeddingCache
    usage: EmbeddingUsageLedger

    # ---------- admin ----------

    def list_providers(self, caller: AdminCaller) -> list[EmbeddingProviderSummary]:
        configured = self.credentials.configured(caller.workspace_id)
        return [
            EmbeddingProviderSummary(
                name=p.manifest.name, label=p.manifest.label, configured=p.manifest.name in configured
            )
            for p in self.plugins.all()
        ]

    def availability(self, workspace_id: WorkspaceId, provider: str) -> EmbeddingAvailability:
        """Decided offline: is there a plugin, and does the workspace have credentials for it."""
        if self.plugins.find(provider) is None:
            return EmbeddingAvailability.UNSUPPORTED
        if provider not in self.credentials.configured(workspace_id):
            return EmbeddingAvailability.NOT_CONFIGURED
        return EmbeddingAvailability.READY

    def check(self, caller: AdminCaller, provider: str, model: str) -> EmbeddingCheck:
        """Embed one short text with the saved credentials. Never raises for provider failures."""
        if not model.strip():
            return EmbeddingCheck(ok=False, error_kind=ProviderErrorKind.INVALID_REQUEST, message="Enter a model id.")
        try:
            plugin, credentials = self._ready(caller.workspace_id, provider)
            raw = plugin.embed(credentials, model.strip(), [CHECK_TEXT], EmbeddingPurpose.QUERY)
            self.usage.record(
                caller.workspace_id, _entry(plugin, model.strip(), EmbeddingPurpose.QUERY, raw.input_tokens)
            )
            vector = normalized(raw.vectors[0]) if raw.vectors else normalized([])
        except EmbeddingUnavailableError as error:
            return EmbeddingCheck(ok=False, error_kind=ProviderErrorKind.INVALID_REQUEST, message=error.message)
        except EmbeddingError as error:
            return EmbeddingCheck(ok=False, error_kind=error.kind, message=error.message)
        return EmbeddingCheck(ok=True, dimension=len(vector))

    # ---------- documents and queries ----------

    def embed_documents(
        self,
        workspace_id: WorkspaceId,
        provider: str,
        model: str,
        texts: Sequence[str],
        knowledge_base_id: UUID | None = None,
    ) -> EmbeddedTexts:
        """Raises `EmbeddingUnavailableError` or `EmbeddingError`. Nothing is cached for a failed batch."""
        plugin, credentials = self._ready(workspace_id, provider)
        hashes = [text_hash(t) for t in texts]
        found = self.documents.get_many(workspace_id, provider, model, sorted(set(hashes)))
        missing = [i for i, h in enumerate(hashes) if h not in found]
        unique_missing = list({hashes[i]: i for i in missing}.values())
        billed = 0
        limits = plugin.manifest
        for group in batches([texts[i] for i in unique_missing], limits.max_batch_inputs, limits.max_batch_chars):
            indexes = [unique_missing[g] for g in group]
            raw = plugin.embed(credentials, model, [texts[i] for i in indexes], EmbeddingPurpose.DOCUMENT)
            if len(raw.vectors) != len(indexes):
                raise EmbeddingError(
                    ProviderErrorKind.UNAVAILABLE, "The provider returned the wrong number of embeddings."
                )
            fresh = {hashes[i]: normalized(v) for i, v in zip(indexes, raw.vectors, strict=True)}
            self.documents.put_many(workspace_id, provider, model, fresh)
            found.update(fresh)
            billed += raw.input_tokens
            self.usage.record(
                workspace_id, _entry(plugin, model, EmbeddingPurpose.DOCUMENT, raw.input_tokens, knowledge_base_id)
            )
        return EmbeddedTexts(vectors=[found[h] for h in hashes], billed_tokens=billed, cached=len(texts) - len(missing))

    def embed_query(self, workspace_id: WorkspaceId, provider: str, model: str, text: str) -> EmbeddedTexts:
        """Raises `EmbeddingUnavailableError` or `EmbeddingError`."""
        plugin, credentials = self._ready(workspace_id, provider)
        key = text_hash(text)
        cached = self.queries.get(workspace_id, provider, model, key)
        if cached is not None:
            return EmbeddedTexts(vectors=[cached], billed_tokens=0, cached=1)
        raw = plugin.embed(credentials, model, [text], EmbeddingPurpose.QUERY)
        if len(raw.vectors) != 1:
            raise EmbeddingError(ProviderErrorKind.UNAVAILABLE, "The provider returned the wrong number of embeddings.")
        vector = normalized(raw.vectors[0])
        self.queries.put(workspace_id, provider, model, key, vector)
        self.usage.record(workspace_id, _entry(plugin, model, EmbeddingPurpose.QUERY, raw.input_tokens))
        return EmbeddedTexts(vectors=[vector], billed_tokens=raw.input_tokens, cached=0)

    # ---------- helpers ----------

    def _ready(self, workspace_id: WorkspaceId, provider: str) -> tuple[EmbeddingPlugin, dict[str, str]]:
        plugin = self.plugins.find(provider)
        if plugin is None:
            raise EmbeddingUnavailableError(f"{provider} cannot create embeddings.")
        credentials = self.credentials.get(workspace_id, provider)
        if credentials is None:
            raise EmbeddingUnavailableError(f"Save the {plugin.manifest.label} credentials first.")
        return plugin, dict(credentials)


def _entry(
    plugin: EmbeddingPlugin,
    model: str,
    purpose: EmbeddingPurpose,
    tokens: int,
    knowledge_base_id: UUID | None = None,
) -> UsageEntry:
    return UsageEntry(
        provider=plugin.manifest.name,
        model=model,
        purpose=purpose,
        input_tokens=tokens,
        knowledge_base_id=knowledge_base_id,
    )
