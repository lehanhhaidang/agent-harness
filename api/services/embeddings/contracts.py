"""Records, ports, and errors of the embeddings slice.

Embedding plugins share credentials with the model provider of the same name: an OpenAI key
saved for chat also embeds. Vectors leave this slice unit-length (L2-normalized), so cosine
similarity is a dot product.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from enums.providers import EmbeddingPurpose, ProviderErrorKind
from libs.caller import WorkspaceId

Vector = tuple[float, ...]
ProgressCallback = Callable[[int, int], None]
"""Called with `(done, total)` chunks embedded so far during document indexing."""
CancelCheck = Callable[[], bool]
"""Returns True when the caller asked to stop embedding before the next batch."""

TRANSIENT_EMBEDDING_ERROR_KINDS = frozenset({ProviderErrorKind.RATE_LIMIT, ProviderErrorKind.UNAVAILABLE})
"""Provider failures that may succeed on retry (429 rate limits, 5xx, timeouts, network glitches)."""

# ---------- records ----------


@dataclass(frozen=True, slots=True)
class EmbeddingPluginManifest:
    name: str
    """Same as the model provider whose credentials it uses."""
    label: str
    max_batch_inputs: int
    """Most texts in one request."""
    max_batch_chars: int
    """Most characters across one request; keeps requests under the provider's token cap."""
    suggested_models: tuple[str, ...] = ()
    """Models of the provider's own service, the best one to start with first. Any other id may still be entered."""


@dataclass(frozen=True, slots=True)
class RawEmbeddings:
    """What a plugin returns for one request, before normalization."""

    vectors: list[list[float]]
    input_tokens: int
    """As reported by the provider; 0 when it reports nothing."""


@dataclass(frozen=True, slots=True)
class EmbeddedTexts:
    vectors: list[Vector]
    """One per input text, in order."""
    billed_tokens: int
    """Tokens the provider charged for this call; cache hits cost nothing."""
    cached: int
    """How many vectors came from the cache."""


@dataclass(frozen=True, slots=True)
class EmbeddingCheck:
    ok: bool
    dimension: int | None = None
    error_kind: ProviderErrorKind | None = None
    message: str | None = None


@dataclass(frozen=True, slots=True)
class EmbeddingProviderSummary:
    name: str
    label: str
    configured: bool
    models: tuple[str, ...] = ()
    """The only choices, for the managed provider; empty when any model id may be entered."""
    suggested_models: tuple[str, ...] = ()
    """The first is what a new knowledge base starts with. Empty when the saved base URL points to another service,
    whose models are unknown."""


@dataclass(frozen=True, slots=True)
class EmbeddingModelChoice:
    provider: str
    model: str


@dataclass(frozen=True, slots=True)
class DefaultEmbedding:
    """What a new knowledge base starts with."""

    choice: EmbeddingModelChoice | None
    """None: keywords only."""
    automatic: bool
    """True when no admin chose it, or the chosen one cannot be used now."""


@dataclass(frozen=True, slots=True)
class EmbedDocumentsRequest:
    """Inputs for embedding a document's searchable chunks."""

    workspace_id: WorkspaceId
    provider: str
    model: str
    texts: Sequence[str]
    knowledge_base_id: UUID | None = None
    on_progress: ProgressCallback | None = None
    should_cancel: CancelCheck | None = None


@dataclass(frozen=True, slots=True)
class UsageEntry:
    provider: str
    model: str
    purpose: EmbeddingPurpose
    input_tokens: int
    knowledge_base_id: UUID | None = None
    """Set for document embeddings; None for queries and checks."""


# ---------- errors ----------


class EmbeddingError(Exception):
    """A provider call failed. `kind` is the shared provider error category; `message` is safe to show."""

    def __init__(self, kind: ProviderErrorKind, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.retry_after = retry_after

    @property
    def retryable(self) -> bool:
        """True when waiting and retrying the same request may succeed (never true for auth/quota/bad input)."""
        return self.kind in TRANSIENT_EMBEDDING_ERROR_KINDS


class EmbeddingUnavailableError(Exception):
    """The workspace cannot embed with this provider: no plugin, or no saved credentials."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class EmbeddingCancelledError(Exception):
    """Raised when `should_cancel` returned True before the next batch; prior batches remain cached."""


# ---------- ports ----------


class EmbeddingPlugin(Protocol):
    @property
    def manifest(self) -> EmbeddingPluginManifest: ...

    def embed(
        self, credentials: Mapping[str, str], model: str, texts: Sequence[str], purpose: EmbeddingPurpose
    ) -> RawEmbeddings:
        """One request. Raises `EmbeddingError`; never more texts than the manifest's batch limits."""
        ...


class EmbeddingPluginCatalog(Protocol):
    def all(self) -> list[EmbeddingPlugin]: ...

    def find(self, name: str) -> EmbeddingPlugin | None: ...


class EmbeddingCredentials(Protocol):
    def get(self, workspace_id: WorkspaceId, provider: str) -> Mapping[str, str] | None:
        """Decrypted credentials of the provider in the workspace, or None when none are saved."""
        ...

    def configured(self, workspace_id: WorkspaceId) -> set[str]: ...


class DocumentEmbeddingCache(Protocol):
    """Vectors of document texts by (workspace, provider, model, SHA-256 of the text).

    Scoped by workspace: one workspace never reads another's entries, so it cannot learn what
    another indexed from cost or timing. Writing an entry that exists is a no-op.
    """

    def get_many(
        self, workspace_id: WorkspaceId, provider: str, model: str, hashes: Sequence[str]
    ) -> dict[str, Vector]: ...

    def put_many(self, workspace_id: WorkspaceId, provider: str, model: str, entries: Mapping[str, Vector]) -> None: ...


class QueryEmbeddingCache(Protocol):
    """Short-lived vectors of queries. Reading an entry extends its life (sliding expiry)."""

    def get(self, workspace_id: WorkspaceId, provider: str, model: str, text_hash: str) -> Vector | None: ...

    def put(self, workspace_id: WorkspaceId, provider: str, model: str, text_hash: str, vector: Vector) -> None: ...


class DefaultEmbeddingStore(Protocol):
    """The embedding model an admin chose for new knowledge bases, at most one per workspace."""

    def get(self, workspace_id: WorkspaceId) -> EmbeddingModelChoice | None: ...

    def save(self, workspace_id: WorkspaceId, choice: EmbeddingModelChoice) -> None: ...

    def clear(self, workspace_id: WorkspaceId) -> None: ...


class EmbeddingUsageLedger(Protocol):
    """One row per billed provider call, kept when documents are deleted, for quotas and billing."""

    def record(self, workspace_id: WorkspaceId, entry: UsageEntry) -> None: ...
