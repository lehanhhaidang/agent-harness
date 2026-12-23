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
import logging
import math
import secrets
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from enums.providers import EmbeddingAvailability, EmbeddingPurpose, ManagedModelKind, ProviderErrorKind
from libs.caller import AdminCaller, WorkspaceId
from services.embeddings.contracts import (
    CancelCheck,
    DefaultEmbedding,
    DefaultEmbeddingStore,
    DocumentEmbeddingCache,
    EmbeddedTexts,
    EmbeddingCancelledError,
    EmbeddingCheck,
    EmbeddingCredentials,
    EmbeddingError,
    EmbeddingModelChoice,
    EmbeddingPlugin,
    EmbeddingPluginCatalog,
    EmbeddingProviderSummary,
    EmbeddingUnavailableError,
    EmbeddingUsageLedger,
    EmbedDocumentsRequest,
    QueryEmbeddingCache,
    RawEmbeddings,
    UsageEntry,
    Vector,
)
from services.managed_models.contracts import ManagedModelNames, require_lent
from services.providers.contracts import MANAGED_PROVIDER

logger = logging.getLogger(__name__)

CHECK_TEXT = "ok"
EMBEDDING_BATCH_MAX_RETRIES = 5
EMBEDDING_RETRY_BASE_SECONDS = 2.0
EMBEDDING_RETRY_MIN_SECONDS = 1.0
EMBEDDING_RETRY_MAX_SECONDS = 60.0
_JITTER_RNG = secrets.SystemRandom()


def _default_jitter() -> float:
    return _JITTER_RNG.uniform(0.75, 1.25)


def retry_delay_seconds(attempt: int, retry_after: float | None, jitter: Callable[[], float]) -> float:
    """Backoff before retry `attempt` (0-indexed), respecting a provider's `Retry-After` within [1s, 60s]."""
    exponential = min(EMBEDDING_RETRY_BASE_SECONDS * (2**attempt), EMBEDDING_RETRY_MAX_SECONDS)
    jittered = min(max(exponential * jitter(), EMBEDDING_RETRY_MIN_SECONDS), EMBEDDING_RETRY_MAX_SECONDS)
    if retry_after is None or not math.isfinite(retry_after) or retry_after <= 0:
        return jittered
    honored = min(max(retry_after, EMBEDDING_RETRY_MIN_SECONDS), EMBEDDING_RETRY_MAX_SECONDS)
    return max(jittered, honored)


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
    sleep: Callable[[float], None] = time.sleep
    jitter: Callable[[], float] = _default_jitter
    max_batch_retries: int = EMBEDDING_BATCH_MAX_RETRIES
    managed: ManagedModelNames | None = None
    defaults: DefaultEmbeddingStore | None = None

    # ---------- admin ----------

    def list_providers(self, caller: AdminCaller) -> list[EmbeddingProviderSummary]:
        configured = self.credentials.configured(caller.workspace_id)
        lent = self._lent(caller.workspace_id)
        return [
            EmbeddingProviderSummary(
                name=p.manifest.name,
                label=p.manifest.label,
                configured=p.manifest.name in configured or p.manifest.name == MANAGED_PROVIDER,
                models=lent if p.manifest.name == MANAGED_PROVIDER else (),
                suggested_models=self._suggested(caller.workspace_id, p, configured),
            )
            for p in self.plugins.all()
            if lent or p.manifest.name != MANAGED_PROVIDER
        ]

    def default(self, caller: AdminCaller) -> DefaultEmbedding:
        """The admin's choice while its provider offers it, else the first configured provider that names a model."""
        providers = [p for p in self.list_providers(caller) if p.configured]
        saved = self.defaults.get(caller.workspace_id) if self.defaults else None
        if saved is not None and any(
            p.name == saved.provider and (not p.models or saved.model in p.models) for p in providers
        ):
            return DefaultEmbedding(saved, automatic=False)
        for provider in providers:
            names = provider.models or provider.suggested_models
            if names:
                return DefaultEmbedding(EmbeddingModelChoice(provider.name, names[0]), automatic=True)
        return DefaultEmbedding(None, automatic=True)

    def set_default(self, caller: AdminCaller, choice: EmbeddingModelChoice | None) -> EmbeddingCheck:
        """Save `choice` only after one test call with it worked; None goes back to automatic without a call.

        Raises `ModelNotAvailableError` for a model the managed provider does not lend.
        """
        assert self.defaults is not None
        if choice is None:
            self.defaults.clear(caller.workspace_id)
            return EmbeddingCheck(ok=True)
        cleaned = EmbeddingModelChoice(choice.provider, choice.model.strip())
        self.availability(caller.workspace_id, cleaned.provider, cleaned.model)
        check = self.check(caller, cleaned.provider, cleaned.model)
        if check.ok:
            self.defaults.save(caller.workspace_id, cleaned)
        return check

    def _suggested(self, workspace_id: WorkspaceId, plugin: EmbeddingPlugin, configured: set[str]) -> tuple[str, ...]:
        manifest = plugin.manifest
        if manifest.suggested_models and manifest.name in configured:
            credentials = self.credentials.get(workspace_id, manifest.name)
            if credentials and credentials.get("base_url"):
                return ()
        return manifest.suggested_models

    def _lent(self, workspace_id: WorkspaceId) -> tuple[str, ...]:
        return self.managed.names(workspace_id, ManagedModelKind.EMBEDDING) if self.managed else ()

    def availability(self, workspace_id: WorkspaceId, provider: str, model: str | None = None) -> EmbeddingAvailability:
        """Decided offline: is there a plugin, and does the workspace have credentials for it.

        Raises `ModelNotAvailableError` for a `model` the managed provider does not lend.
        """
        if provider == MANAGED_PROVIDER:
            require_lent(self.managed, workspace_id, ManagedModelKind.EMBEDDING, (provider, model))
            return EmbeddingAvailability.READY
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

    def embed_documents(self, request: EmbedDocumentsRequest) -> EmbeddedTexts:
        """Embed document texts in batches, retrying transient provider failures (`429`, `5xx`) per batch.

        Raises `EmbeddingUnavailableError` or `EmbeddingError`. Completed batches stay cached even if
        a later batch fails, so retries resume without re-billing.
        """
        plugin, credentials = self._ready(request.workspace_id, request.provider)
        behind = self._behind(request.workspace_id, request.provider, request.model)
        hashes = [text_hash(behind + t) for t in request.texts]
        hash_counts = Counter(hashes)
        found = self.documents.get_many(request.workspace_id, request.provider, request.model, sorted(hash_counts))
        missing = [i for i, h in enumerate(hashes) if h not in found]
        unique_missing = list({hashes[i]: i for i in missing}.values())
        total = len(request.texts)
        done = total - len(missing)
        if request.on_progress is not None:
            request.on_progress(done, total)
        billed = 0
        limits = plugin.manifest
        for group in batches(
            [request.texts[i] for i in unique_missing], limits.max_batch_inputs, limits.max_batch_chars
        ):
            if request.should_cancel is not None and request.should_cancel():
                raise EmbeddingCancelledError
            indexes = [unique_missing[g] for g in group]
            raw = self._embed_batch_with_retry(
                plugin,
                credentials,
                request.model,
                [request.texts[i] for i in indexes],
                should_cancel=request.should_cancel,
            )
            fresh = {hashes[i]: normalized(v) for i, v in zip(indexes, raw.vectors, strict=True)}
            self.documents.put_many(request.workspace_id, request.provider, request.model, fresh)
            found.update(fresh)
            billed += raw.input_tokens
            self.usage.record(
                request.workspace_id,
                _entry(plugin, request.model, EmbeddingPurpose.DOCUMENT, raw.input_tokens, request.knowledge_base_id),
            )
            done += sum(hash_counts[h] for h in fresh)
            if request.on_progress is not None:
                request.on_progress(done, total)
        return EmbeddedTexts(vectors=[found[h] for h in hashes], billed_tokens=billed, cached=total - len(missing))

    def _embed_batch_with_retry(
        self,
        plugin: EmbeddingPlugin,
        credentials: Mapping[str, str],
        model: str,
        batch_texts: Sequence[str],
        *,
        should_cancel: CancelCheck | None = None,
    ) -> RawEmbeddings:
        for attempt in range(self.max_batch_retries + 1):
            if should_cancel is not None and should_cancel():
                raise EmbeddingCancelledError
            try:
                raw = plugin.embed(credentials, model, batch_texts, EmbeddingPurpose.DOCUMENT)
            except EmbeddingError as error:
                if not error.retryable or attempt >= self.max_batch_retries:
                    raise
                if should_cancel is not None and should_cancel():
                    raise EmbeddingCancelledError from error
                delay = retry_delay_seconds(attempt, error.retry_after, self.jitter)
                logger.warning(
                    "embedding batch failed with %s (%s/%s); retrying in %.1fs",
                    error.kind.value,
                    attempt + 1,
                    self.max_batch_retries,
                    delay,
                )
                self.sleep(delay)
                continue
            if len(raw.vectors) != len(batch_texts):
                raise EmbeddingError(
                    ProviderErrorKind.UNAVAILABLE, "The provider returned the wrong number of embeddings."
                )
            return raw
        raise AssertionError("unreachable")  # pragma: no cover

    def embed_query(self, workspace_id: WorkspaceId, provider: str, model: str, text: str) -> EmbeddedTexts:
        """Raises `EmbeddingUnavailableError` or `EmbeddingError`."""
        plugin, credentials = self._ready(workspace_id, provider)
        key = text_hash(self._behind(workspace_id, provider, model) + text)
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

    def _behind(self, workspace_id: WorkspaceId, provider: str, model: str) -> str:
        """Goes into the cache keys: the system admin can put another model behind a lent name, and vectors of
        the old one must not be found again."""
        behind = self.managed.upstream(workspace_id, model) if self.managed and provider == MANAGED_PROVIDER else None
        return "\0".join((*behind, "")) if behind else ""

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
