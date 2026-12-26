"""Records, ports, and errors of the knowledge slice.

Every caller of an app reads all of the app's knowledge bases; per-user access comes later with the
Access module (spec AC-01).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, NewType, Protocol
from uuid import UUID

from domain.knowledge.properties import PropertyCondition, PropertyField, PropertyValue
from enums.knowledge import (
    ChunkMode,
    DocumentStatus,
    FusionMode,
    ParentMode,
    ReaderKind,
    RetrievalMethod,
    RetrievalMode,
    SearchMode,
)
from enums.providers import EmbeddingAvailability
from libs.caller import AccountId, AppId, WorkspaceId
from services.external_knowledge.contracts import ExternalApiId
from services.files.contracts import FileId, FileKey, StoredFile
from services.ingestion.contracts import ReaderStatus

KnowledgeBaseId = NewType("KnowledgeBaseId", UUID)
DocumentId = NewType("DocumentId", UUID)
SegmentId = NewType("SegmentId", UUID)

# ---------- settings ----------


@dataclass(frozen=True, slots=True)
class GeneralChunking:
    mode: Literal[ChunkMode.GENERAL] = ChunkMode.GENERAL
    max_chars: int = 500
    overlap_chars: int = 50


@dataclass(frozen=True, slots=True)
class ParentChildChunking:
    mode: Literal[ChunkMode.PARENT_CHILD] = ChunkMode.PARENT_CHILD
    parent_mode: ParentMode = ParentMode.PARAGRAPH
    parent_max_chars: int = 1024
    """Ignored when `parent_mode` is `FULL_DOCUMENT`."""
    child_max_chars: int = 512


ChunkSettings = GeneralChunking | ParentChildChunking


@dataclass(frozen=True, slots=True)
class EmbeddingChoice:
    """Both None: not chosen yet; documents cannot be indexed until it is."""

    provider: str | None = None
    model: str | None = None


@dataclass(frozen=True, slots=True)
class RetrievalSettings:
    """How a caller searches one or more knowledge bases (retrieval test, workflow node, etc.)."""

    method: RetrievalMethod = RetrievalMethod.HYBRID
    fusion_mode: FusionMode = FusionMode.RRF
    """Hybrid only: scale-free RRF (default) or weighted linear sum."""
    vector_weight: float = 0.7
    """Hybrid only; the keyword weight is `1 - vector_weight`."""
    top_k: int = 4
    score_threshold: float | None = None
    """None: no threshold."""
    rerank_enabled: bool = False
    rerank_provider: str | None = None
    rerank_model: str | None = None


@dataclass(frozen=True, slots=True)
class ExternalSource:
    """Where an external knowledge base is searched: a connection and the service's own knowledge id."""

    api_id: ExternalApiId
    knowledge_id: str


@dataclass(frozen=True, slots=True)
class KnowledgeBaseSettings:
    """Indexing and source settings of a knowledge base, validated and normalized by the service.

    Retrieval settings (search method, fusion, rerank, top_k, threshold) belong to callers
    (agents, workflow knowledge nodes, and retrieval testing), not the knowledge base itself.
    """

    name: str
    description: str = ""
    chunking: ChunkSettings = field(default_factory=GeneralChunking)
    embedding: EmbeddingChoice = field(default_factory=EmbeddingChoice)
    reader: ReaderKind = ReaderKind.BUILTIN
    reader_fallback: bool = False
    """When the chosen reader fails, try the built-in one instead of reporting an error."""
    external: ExternalSource | None = None
    """Set for an external knowledge base: no documents; chunking, embedding, and reader do not apply.
    Fixed at creation: a base cannot switch between internal and external."""


@dataclass(frozen=True, slots=True)
class AppRetrievalSettings:
    """How an app searches and merges what its knowledge bases find."""

    method: RetrievalMethod = RetrievalMethod.HYBRID
    fusion_mode: FusionMode = FusionMode.RRF
    """Hybrid only: scale-free RRF (default) or weighted linear sum."""
    vector_weight: float = 0.7
    """Hybrid only; the keyword weight is `1 - vector_weight`."""
    top_k: int = 4
    score_threshold: float | None = None
    """None: no threshold."""
    rerank_enabled: bool = False
    """Rerank the merged list with a rerank model when enabled and configured."""
    rerank_provider: str | None = None
    rerank_model: str | None = None
    show_sources: bool = True
    """Send the sources to the widget. They are stored on the message either way."""
    retrieval_mode: RetrievalMode = RetrievalMode.AUTOMATIC
    """Automatic injects chunks before the LLM; agent_driven lets the agent search via tools."""
    query_rewrite_enabled: bool = True
    """Rewrite multi-turn follow-up queries before automatic retrieval; skipped on turn 1."""


@dataclass(frozen=True, slots=True)
class AppKnowledge:
    knowledge_base_ids: tuple[KnowledgeBaseId, ...] = ()
    """In the order the admin listed them; empty means the app answers without knowledge."""
    retrieval: AppRetrievalSettings = field(default_factory=AppRetrievalSettings)
    filters: Mapping[KnowledgeBaseId, tuple[PropertyCondition, ...]] = field(default_factory=dict)
    """Conditions on document properties, per linked base, that every search of the app applies. Bases without
    conditions are left out."""


# ---------- records ----------


@dataclass(frozen=True, slots=True)
class KnowledgeBaseRecord:
    id: KnowledgeBaseId
    settings: KnowledgeBaseSettings
    embedding_dimension: int | None
    """None until the first document is embedded with the current model."""
    document_count: int
    created_at: datetime
    property_fields: tuple[PropertyField, ...] = ()
    """The properties its documents may have, in the admin's order; always empty for an external base."""

    @property
    def search_mode(self) -> SearchMode:
        """External for an external base; else hybrid with an embedding model, full text only without one."""
        if self.settings.external is not None:
            return SearchMode.EXTERNAL
        return SearchMode.HYBRID if self.settings.embedding.provider else SearchMode.FULL_TEXT


@dataclass(frozen=True, slots=True)
class IndexingProgress:
    """Live per-document embedding progress (`done <= total`)."""

    done: int
    total: int


@dataclass(frozen=True, slots=True)
class DocumentRecord:
    id: DocumentId
    knowledge_base_id: KnowledgeBaseId
    name: str
    extension: str
    size_bytes: int
    status: DocumentStatus
    error: str | None
    enabled: bool
    char_count: int
    segment_count: int
    created_at: datetime
    warnings: tuple[str, ...] = ()
    """From the last indexing: a legacy font (`legacy_vietnamese_font`), no embedding model (`no_embedding_model`)."""
    progress: IndexingProgress | None = None
    """Present while `status` is `embedding` and live progress is available; None otherwise."""
    properties: Mapping[str, PropertyValue] = field(default_factory=dict)
    """Values of the base's property fields; a field without a value is absent."""


@dataclass(frozen=True, slots=True)
class SegmentRecord:
    id: SegmentId
    document_id: DocumentId
    parent_id: SegmentId | None
    """Set on child chunks in parent-child mode."""
    position: int
    content: str
    char_count: int
    enabled: bool
    heading: str = ""
    """Path of the chunk's section; empty outside any section."""


@dataclass(frozen=True, slots=True)
class SegmentPage:
    items: list[SegmentRecord]
    total: int


@dataclass(frozen=True, slots=True)
class NewDocument:
    """What the store records for an upload whose bytes are already stored."""

    file: StoredFile
    name: str
    created_by: AccountId | None
    """None for documents the harness adds itself (the Setup Agent's guide)."""
    status: DocumentStatus = DocumentStatus.QUEUED
    """`PENDING` when uploaded without starting indexing immediately."""


@dataclass(frozen=True, slots=True)
class PropertyChange:
    """New property values for documents of one base, checked against `fields`."""

    workspace_id: WorkspaceId
    knowledge_base_id: KnowledgeBaseId
    document_ids: tuple[DocumentId, ...]
    fields: tuple[PropertyField, ...]
    values: Mapping[str, PropertyValue | None]
    """None removes the value; fields left out keep theirs."""


@dataclass(frozen=True, slots=True)
class PendingFile:
    """An uploaded file not yet used by any document (the first step of creating a knowledge base)."""

    id: FileId
    name: str
    extension: str
    size_bytes: int
    key: FileKey
    created_at: datetime


@dataclass(frozen=True, slots=True)
class RemovedFiles:
    """Storage keys whose rows were deleted; the caller removes the bytes after the commit."""

    keys: tuple[FileKey, ...]


# ---------- errors ----------


class KnowledgeError(Exception):
    """Base error of the knowledge slice. `message` is safe to show to the admin."""

    message = "The request could not be completed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message


class KnowledgeBaseNotFoundError(KnowledgeError):
    message = "The knowledge base does not exist."


class KnowledgeBaseNameTakenError(KnowledgeError):
    message = "A knowledge base with this name already exists."


class DocumentNotFoundError(KnowledgeError):
    message = "The document does not exist."


class SegmentNotFoundError(KnowledgeError):
    message = "The segment does not exist."


class InvalidKnowledgeSettingsError(KnowledgeError):
    message = "Some knowledge base settings are invalid."


class PropertyFieldInUseError(KnowledgeError):
    """`used_by` names the apps whose conditions use the field."""

    def __init__(self, field_name: str, used_by: tuple[str, ...]) -> None:
        super().__init__(f'The field "{field_name}" is used in the conditions of: {", ".join(used_by)}.')
        self.field_name = field_name
        self.used_by = used_by


class PropertyFieldHasValuesError(KnowledgeError):
    message = "The type of a field cannot change while documents have values for it."


class PropertyFieldsChangedError(KnowledgeError):
    message = "The fields of a knowledge base changed meanwhile. Reload and try again."


class PendingFileNotFoundError(KnowledgeError):
    message = "This uploaded file does not exist or is already part of a knowledge base."


class UnreadableFileError(KnowledgeError):
    """The reader could not read the file; `failure` says why."""

    def __init__(self, failure: str, message: str) -> None:
        super().__init__(message)
        self.failure = failure


class PreviewBusyError(KnowledgeError):
    message = "Other files are being read for a preview. Try again in a moment."


class ExternalKnowledgeBaseError(KnowledgeError):
    message = "External knowledge bases have no documents or segments; their service holds the content."


# ---------- ports ----------


class GraphCleanup(Protocol):
    def enqueue(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> None:
        """Take what was deleted out of the knowledge base's graph, in the background."""
        ...


class KnowledgeStore(Protocol):
    """Knowledge bases, documents, and segments, scoped by workspace.

    Every method filters by `workspace_id` and, below a knowledge base, by its id, and raises
    the matching `...NotFoundError` when a target is outside that scope. Each call is one
    transaction.

    Invariant: changing the embedding provider or model resets `embedding_dimension` and puts every
      document back to `QUEUED`, so each is embedded again with the new model.
    """

    def create_knowledge_base(self, workspace_id: WorkspaceId, settings: KnowledgeBaseSettings) -> KnowledgeBaseRecord:
        """Raises `KnowledgeBaseNameTakenError`."""
        ...

    def list_knowledge_bases(self, workspace_id: WorkspaceId) -> list[KnowledgeBaseRecord]: ...

    def get_knowledge_base(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> KnowledgeBaseRecord: ...

    def update_knowledge_base(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, settings: KnowledgeBaseSettings
    ) -> KnowledgeBaseRecord:
        """Raises `KnowledgeBaseNameTakenError`. See the embedding invariant above."""
        ...

    def set_property_fields(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, fields: Sequence[PropertyField]
    ) -> KnowledgeBaseRecord:
        """Replace the base's property fields. Documents lose their values of removed fields.

        Raises `PropertyFieldInUseError` when a removed or retyped field is in an app's conditions, and
        `PropertyFieldHasValuesError` when a retyped field has values.
        """
        ...

    def delete_knowledge_base(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> RemovedFiles:
        """Deletes its documents, segments, and file rows."""
        ...

    def add_document(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, document: NewDocument) -> DocumentRecord:
        """Records the file and a `QUEUED` document at the end of the knowledge base."""
        ...

    def add_pending_file(self, workspace_id: WorkspaceId, file: StoredFile, created_by: AccountId) -> PendingFile:
        """Records an uploaded file that no document uses yet."""
        ...

    def get_pending_file(self, workspace_id: WorkspaceId, file_id: FileId) -> PendingFile:
        """Raises `PendingFileNotFoundError`, also when a document already uses the file."""
        ...

    def delete_pending_file(self, workspace_id: WorkspaceId, file_id: FileId) -> RemovedFiles:
        """Raises `PendingFileNotFoundError`, also when a document already uses the file."""
        ...

    def add_documents_from_files(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, file_ids: Sequence[FileId], created_by: AccountId
    ) -> list[DocumentRecord]:
        """`QUEUED` documents for pending files, in the given order, at the end of the knowledge base.

        All or nothing: raises `PendingFileNotFoundError` when any file is missing or already used.
        """
        ...

    def list_documents(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> list[DocumentRecord]: ...

    def get_document(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> DocumentRecord: ...

    def set_document_enabled(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId, enabled: bool
    ) -> DocumentRecord: ...

    def change_document_properties(self, change: PropertyChange) -> list[DocumentRecord]:
        """Apply the change to every document named, or to none, and return them in the given order.

        Never queues indexing. Raises `DocumentNotFoundError`, or `PropertyFieldsChangedError` when the base's
        fields are no longer `change.fields`.
        """
        ...

    def delete_document(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId
    ) -> RemovedFiles: ...

    def requeue_document(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> DocumentRecord:
        """Back to `queued` and forget the indexed version, so the next indexing run does the work again."""
        ...

    def cancel_document(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> DocumentRecord:
        """Mark an active document `cancelled` (no-op for documents that are already finished)."""
        ...

    def list_segments(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId, offset: int, limit: int
    ) -> SegmentPage: ...

    def set_segment_enabled(
        self,
        workspace_id: WorkspaceId,
        kb_id: KnowledgeBaseId,
        doc_id: DocumentId,
        segment_id: SegmentId,
        enabled: bool,
    ) -> SegmentRecord: ...


class EmbeddingProviders(Protocol):
    def availability(self, workspace_id: WorkspaceId, provider: str, model: str | None = None) -> EmbeddingAvailability:
        """Decided without calling the provider: a plugin exists and the workspace saved credentials.

        Raises `ModelNotAvailableError` for a model of the managed provider that is not lent.
        """
        ...


class IndexQueue(Protocol):
    def enqueue(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> None:
        """Ask a worker to index the document. Sent after the write that made it necessary commits."""
        ...


class IndexingProgressStore(Protocol):
    """Ephemeral per-document embedding progress, kept out of Postgres to avoid per-batch writes."""

    def set(self, doc_id: DocumentId, done: int, total: int) -> None:
        """Record `done` of `total` chunks embedded for `doc_id`, refreshing its TTL."""
        ...

    def clear(self, doc_id: DocumentId) -> None:
        """Remove any progress entry for `doc_id` once indexing finishes or fails."""
        ...

    def get_many(self, doc_ids: Sequence[DocumentId]) -> dict[DocumentId, IndexingProgress]:
        """Current progress for each id that has a live entry; missing or invalid entries are omitted."""
        ...


class IndexingCancelStore(Protocol):
    """Cooperative cancellation signal shared between the API and Celery ingestion workers."""

    def request_cancel(self, doc_id: DocumentId) -> None:
        """Ask any active indexer for `doc_id` to stop before the next stage or embedding batch."""
        ...

    def is_cancelled(self, doc_id: DocumentId) -> bool:
        """True when an admin asked to stop or delete `doc_id`."""
        ...

    def clear_cancel(self, doc_id: DocumentId) -> None:
        """Remove the cancel signal once acknowledged or before a fresh re-index."""
        ...


class KnowledgeBaseSource(Protocol):
    def get_knowledge_base(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> KnowledgeBaseRecord:
        """Raises `KnowledgeBaseNotFoundError`."""
        ...


class AppKnowledgeStore(Protocol):
    def get_app_knowledge(self, workspace_id: WorkspaceId, app_id: AppId) -> AppKnowledge:
        """Raises `AppNotFoundError`. Defaults when the app has never been configured."""
        ...

    def set_app_knowledge(self, workspace_id: WorkspaceId, app_id: AppId, knowledge: AppKnowledge) -> AppKnowledge:
        """Replace the app's knowledge bases and settings in one transaction.

        Raises `AppNotFoundError`, `KnowledgeBaseNotFoundError` when a knowledge base is not in the workspace, or
        `PropertyFieldsChangedError` when a condition is on a field its base no longer has.
        """
        ...


class ReaderAvailability(Protocol):
    def is_configured(self, kind: ReaderKind) -> bool:
        """Whether this install offers the reader (decided without calling it)."""
        ...

    def statuses(self) -> list[ReaderStatus]:
        """Every reader kind, whether it is installed, and whether it answers now (a short network check)."""
        ...
