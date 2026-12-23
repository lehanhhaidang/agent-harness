"""Records and ports of retrieval.

The index returns only chunks of enabled documents and segments of the searched knowledge base
(pre-filter), so `top_k`, scores, and timing never reveal what is disabled.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from domain.knowledge.properties import PropertyCondition, PropertyField
from enums.knowledge import RetrievalMethod, RetrievalMode
from libs.caller import AppId, WorkspaceId
from services.embeddings.contracts import EmbeddedTexts
from services.external_knowledge.contracts import ExternalQuery, ExternalRecord
from services.knowledge.contracts import (
    AppKnowledge,
    DocumentId,
    ExternalSource,
    KnowledgeBaseId,
    KnowledgeBaseRecord,
    RetrievalSettings,
    SegmentId,
)

MAX_QUERY_CHARS = 2000
"""Longer questions are cut before searching; embedding models cap their input too."""


# ---------- records ----------


@dataclass(frozen=True, slots=True)
class Requester:
    """Who is asking, from verified state only: the identity an external knowledge service may be told
    (see `IdentityMode`)."""

    subject: str | None = None
    """The host's user id; None for anonymous visitors and for admins testing retrieval."""
    attributes: Mapping[str, str] = field(default_factory=dict)
    """Other verified claims, such as name and email."""


@dataclass(frozen=True, slots=True)
class MultiRetrievalRequest:
    """Query across one or more knowledge bases with caller-supplied retrieval settings."""

    workspace_id: WorkspaceId
    knowledge_base_ids: Sequence[KnowledgeBaseId]
    requester: Requester
    query: str
    settings: RetrievalSettings = field(default_factory=RetrievalSettings)
    skip_missing: bool = False
    filters: Mapping[KnowledgeBaseId, tuple[PropertyCondition, ...]] = field(default_factory=dict)
    """Checked conditions on document properties, per base."""


@dataclass(frozen=True, slots=True)
class SearchScope:
    """Where to search; every index query is limited to it."""

    workspace_id: WorkspaceId
    knowledge_base_id: KnowledgeBaseId
    conditions: tuple[PropertyCondition, ...] = ()
    """On document properties, with `today` already resolved."""


@dataclass(frozen=True, slots=True)
class ContextWindow:
    """Scoped lookup for top-level neighboring segments around `position` in one document."""

    workspace_id: WorkspaceId
    knowledge_base_ids: Sequence[KnowledgeBaseId]
    document_id: DocumentId
    position: int
    before: int
    after: int
    filters: Mapping[KnowledgeBaseId, tuple[PropertyCondition, ...]] = field(default_factory=dict)
    """Per base, with `today` already resolved. A document outside them cannot be read."""


@dataclass(frozen=True, slots=True)
class DocumentContextRequest:
    """App-scoped request to read neighboring passages of a document (spec P1-later-03)."""

    workspace_id: WorkspaceId
    app_id: AppId
    requester: Requester
    document_id: DocumentId
    position: int
    before: int = 1
    after: int = 2


@dataclass(frozen=True, slots=True)
class Candidate:
    """A searchable chunk the scope may read, as found by one search method."""

    segment_id: SegmentId
    document_id: DocumentId
    document_name: str
    content: str
    position: int
    page: int | None
    parent_id: SegmentId | None
    vector_score: float | None
    """Cosine similarity to the query vector; None without a query vector or a stored vector."""
    heading: str = ""
    """Path of the chunk's section; empty outside any section."""


@dataclass(frozen=True, slots=True)
class ParentSegment:
    segment_id: SegmentId
    content: str
    position: int
    page: int | None
    heading: str = ""


@dataclass(frozen=True, slots=True)
class MatchedChild:
    segment_id: SegmentId
    content: str
    score: float
    heading: str = ""


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    """One result. In parent-child bases it is the parent, with the children that matched."""

    knowledge_base_id: KnowledgeBaseId
    document_id: DocumentId | None
    """None for a record from an external knowledge base, which has no documents here."""
    document_name: str
    """The record's title for an external record."""
    segment_id: SegmentId | None
    """None for a record from an external knowledge base."""
    content: str
    position: int
    page: int | None
    score: float
    vector_score: float | None
    keyword_score: float | None
    children: tuple[MatchedChild, ...] = ()
    """Parent-child bases: the children that matched, best first."""
    parent_id: SegmentId | None = None
    """Set on a child before it is replaced by its parent; None in results."""
    heading: str = ""
    """Path of the section, such as "Chapter 1 > Leave". Empty outside any section, for a parent that holds the
    whole document, and for external records."""
    from_graph: bool = False
    """Added because the knowledge graph relates it to the question; such a chunk has no search score."""


@dataclass(frozen=True, slots=True)
class KnowledgeRelation:
    """How two things named in the documents relate, as the knowledge graph has it."""

    source: str
    target: str
    description: str
    segment_ids: tuple[SegmentId, ...]
    """The passages that state it, all among the result's chunks."""


@dataclass(frozen=True, slots=True)
class GraphContext:
    """What one knowledge base's graph adds to a question."""

    relations: tuple[KnowledgeRelation, ...] = ()
    chunks: tuple[RetrievedChunk, ...] = ()


class RetrievalWarning(StrEnum):
    QUERY_EMBEDDING_FAILED = "query_embedding_failed"
    """The query could not be embedded, so only keywords were searched."""
    NO_VECTORS = "no_vectors"
    """The base has an embedding model but no stored vectors yet, so only keywords were searched."""
    NO_KEYWORDS = "no_keywords"
    """The question has no keyword tokens (only punctuation, for example)."""
    EXTERNAL_FAILED = "external_failed"
    """An external knowledge service could not be reached or answered outside the contract."""
    RERANK_FAILED = "rerank_failed"
    """The rerank provider failed or timed out; results fell back to pre-rerank ordering."""
    GRAPH_FAILED = "graph_failed"
    """The knowledge graph could not be searched; the other results are complete."""


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    chunks: tuple[RetrievedChunk, ...]
    method: RetrievalMethod | None
    """The method actually used, which falls back to full text when vectors are unavailable;
    None for an external knowledge base, whose service decides."""
    warnings: tuple[RetrievalWarning, ...] = ()
    relations: tuple[KnowledgeRelation, ...] = ()


@dataclass(frozen=True, slots=True)
class AppRetrievalResult:
    chunks: tuple[RetrievedChunk, ...] = ()
    warnings: tuple[RetrievalWarning, ...] = ()
    show_sources: bool = True
    searched: bool = False
    """False when the app has no knowledge bases, so nothing was searched."""
    relations: tuple[KnowledgeRelation, ...] = ()


@dataclass(frozen=True, slots=True)
class AppRetrievalPolicy:
    """How `ChatRunService` should run pre-turn retrieval for an app (spec P1-later-04)."""

    has_knowledge: bool = False
    retrieval_mode: RetrievalMode = RetrievalMode.AUTOMATIC
    query_rewrite_enabled: bool = True
    show_sources: bool = True


@dataclass(frozen=True, slots=True)
class FilterableField:
    """A property the model may filter by, with values in use so it can pick a real one."""

    field: PropertyField
    values: tuple[str, ...] = ()
    """Text fields only, among the documents the app may find."""
    more_values: bool = False


@dataclass(frozen=True, slots=True)
class KnowledgeBaseSummary:
    """A knowledge base as the model may be told about it: its name and the admin's description."""

    id: KnowledgeBaseId
    name: str
    description: str
    """Empty when the admin wrote none."""
    fields: tuple[FilterableField, ...] = ()


# ---------- ports ----------


class KnowledgeBases(Protocol):
    def get_knowledge_base(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> KnowledgeBaseRecord:
        """Raises `KnowledgeBaseNotFoundError`."""
        ...


class AppKnowledgeSource(Protocol):
    def get_app_knowledge(self, workspace_id: WorkspaceId, app_id: AppId) -> AppKnowledge:
        """Raises `AppNotFoundError`."""
        ...


class ExternalSearch(Protocol):
    def search(
        self, workspace_id: WorkspaceId, source: ExternalSource, query: ExternalQuery, requester: Requester
    ) -> list[ExternalRecord]:
        """Ask the external service. Raises `ExternalCallError` or `ExternalApiNotFoundError`."""
        ...


class GraphSearch(Protocol):
    def search(self, scope: SearchScope, kb: KnowledgeBaseRecord, query: str, limit: int) -> GraphContext:
        """What the base's graph knows about the question, with at most `limit` passages. Empty without a graph.

        Nothing comes from a document outside `scope`.

        Raises `GraphSearchError`."""
        ...


class GraphSearchError(Exception):
    """The graph could not be searched; callers go on without it."""


class SearchIndex(Protocol):
    def vector_search(self, scope: SearchScope, query_vector: Sequence[float], limit: int) -> list[Candidate]:
        """Nearest chunks by cosine similarity, best first. Empty when the base has no vectors."""
        ...

    def keyword_search(
        self, scope: SearchScope, query_tokens: Sequence[str], query_vector: Sequence[float] | None, limit: int
    ) -> list[Candidate]:
        """Chunks sharing at least one token with the query, most shared tokens first.

        With `query_vector`, each candidate also carries its vector score, so hybrid search can
        rescore keyword hits on the same scale.
        """
        ...

    def parents(self, scope: SearchScope, parent_ids: Sequence[SegmentId]) -> list[ParentSegment]: ...

    def values_in_use(self, scope: SearchScope, names: Sequence[str], limit: int) -> dict[str, list[str]]:
        """Up to `limit` different values of each text property, sorted, among the documents in `scope`."""
        ...

    def read_context(self, window: ContextWindow) -> list[RetrievedChunk]:
        """Top-level enabled segments in `window`, ordered by position ASC."""
        ...


class QueryEmbedder(Protocol):
    def embed_query(self, workspace_id: WorkspaceId, provider: str, model: str, text: str) -> EmbeddedTexts:
        """Raises `EmbeddingUnavailableError` or `EmbeddingError`."""
        ...


class RerankError(Exception):
    """Reranking failed (timeout, provider error, or invalid response); callers fall back cleanly."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True, slots=True)
class RerankPluginManifest:
    name: str
    label: str
    description: str
    model_placeholder: str = "cohere/rerank-v3.5"
    requires_custom_base_url: bool = False
    """True for OpenAI-compatible plugins whose default upstream (api.openai.com) has no `/rerank` endpoint."""


@dataclass(frozen=True, slots=True)
class RerankProviderSummary:
    name: str
    label: str
    configured: bool
    model_placeholder: str = "cohere/rerank-v3.5"
    models: tuple[str, ...] = ()
    """The only choices, for the managed provider; empty when any model id may be entered."""


class RerankPlugin(Protocol):
    @property
    def manifest(self) -> RerankPluginManifest: ...

    def rerank(
        self,
        credentials: Mapping[str, str],
        model: str,
        query: str,
        documents: Sequence[str],
        top_n: int,
    ) -> list[tuple[int, float]]:
        """Return `(document_index, score)` pairs in descending relevance order. Raises `RerankError`."""
        ...


class RerankPluginCatalog(Protocol):
    def all(self) -> list[RerankPlugin]: ...

    def find(self, name: str) -> RerankPlugin | None: ...


class RerankCredentials(Protocol):
    def get(self, workspace_id: WorkspaceId, provider: str) -> Mapping[str, str] | None: ...

    def configured(self, workspace_id: WorkspaceId) -> set[str]: ...


@dataclass(frozen=True, slots=True)
class RerankRequest:
    workspace_id: WorkspaceId
    provider: str
    model: str
    query: str
    chunks: Sequence[RetrievedChunk]
    top_n: int


class Reranker(Protocol):
    """Reorders scored chunks with a rerank model. Raises `RerankError` on failure."""

    def rerank(self, request: RerankRequest) -> list[RetrievedChunk]: ...
