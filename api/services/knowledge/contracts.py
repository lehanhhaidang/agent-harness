"""Records, ports, and errors of the knowledge slice.

Who may read what: a knowledge base lists the app roles that may read it; a document
may narrow that to a subset, and without its own list it inherits the knowledge base's.
Roles are `app_roles` IDs, never names.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, NewType, Protocol
from uuid import UUID

from enums.knowledge import ChunkMode, DocumentStatus, ParentMode, ReaderKind, RetrievalMethod, SearchMode
from enums.providers import EmbeddingAvailability
from libs.caller import AccountId, AppId, WorkspaceId
from services.apps.contracts import RoleId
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
    method: RetrievalMethod = RetrievalMethod.HYBRID
    vector_weight: float = 0.7
    """Hybrid only; the keyword weight is `1 - vector_weight`."""
    top_k: int = 4
    score_threshold: float | None = None
    """None: no threshold."""
    rerank_enabled: bool = False


@dataclass(frozen=True, slots=True)
class ExternalSource:
    """Where an external knowledge base is searched: a connection and the service's own knowledge id."""

    api_id: ExternalApiId
    knowledge_id: str


@dataclass(frozen=True, slots=True)
class KnowledgeBaseSettings:
    """Validated and normalized by the service."""

    name: str
    description: str = ""
    chunking: ChunkSettings = field(default_factory=GeneralChunking)
    embedding: EmbeddingChoice = field(default_factory=EmbeddingChoice)
    reader: ReaderKind = ReaderKind.BUILTIN
    reader_fallback: bool = False
    """When the chosen reader fails, try the built-in one instead of reporting an error."""
    retrieval: RetrievalSettings = field(default_factory=RetrievalSettings)
    external: ExternalSource | None = None
    """Set for an external knowledge base: no documents; chunking, embedding, and reader do not apply.
    Fixed at creation: a base cannot switch between internal and external."""


@dataclass(frozen=True, slots=True)
class AppRetrievalSettings:
    """How an app merges what its knowledge bases find (sources: an established platform's app-level
    settings for retrieving from several knowledge bases).

    Each knowledge base searches with its own method and weights and returns up to `top_k`
    candidates; the merged list is cut by `score_threshold` and `top_k` here, because one
    knowledge base can serve several apps with different needs.
    """

    top_k: int = 4
    score_threshold: float | None = None
    """None: no threshold."""
    rerank_enabled: bool = False
    """Rerank the merged list with a rerank model; refused until one is installed."""
    show_sources: bool = True
    """Send the sources to the widget. They are stored on the message either way."""


@dataclass(frozen=True, slots=True)
class AppKnowledge:
    knowledge_base_ids: tuple[KnowledgeBaseId, ...] = ()
    """In the order the admin listed them; empty means the app answers without knowledge."""
    retrieval: AppRetrievalSettings = field(default_factory=AppRetrievalSettings)


# ---------- records ----------


@dataclass(frozen=True, slots=True)
class KnowledgeBaseRecord:
    id: KnowledgeBaseId
    settings: KnowledgeBaseSettings
    embedding_dimension: int | None
    """None until the first document is embedded with the current model."""
    role_ids: tuple[RoleId, ...]
    """Roles that may read it. Empty: nobody."""
    document_count: int
    created_at: datetime

    @property
    def search_mode(self) -> SearchMode:
        """External for an external base; else hybrid with an embedding model, full text only without one."""
        if self.settings.external is not None:
            return SearchMode.EXTERNAL
        return SearchMode.HYBRID if self.settings.embedding.provider else SearchMode.FULL_TEXT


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
    role_ids: tuple[RoleId, ...]
    """The document's own roles. Empty: it inherits the knowledge base's roles."""
    created_at: datetime
    warnings: tuple[str, ...] = ()
    """From the last indexing: a legacy font (`legacy_vietnamese_font`), no embedding model (`no_embedding_model`)."""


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


@dataclass(frozen=True, slots=True)
class SegmentPage:
    items: list[SegmentRecord]
    total: int


@dataclass(frozen=True, slots=True)
class RoleOption:
    """An app role an admin can grant read access to."""

    id: RoleId
    app_id: AppId
    app_name: str
    name: str


@dataclass(frozen=True, slots=True)
class NewDocument:
    """What the store records for an upload whose bytes are already stored."""

    file: StoredFile
    name: str
    created_by: AccountId | None
    """None for documents the harness adds itself (the Setup Agent's guide)."""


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


class UnknownRolesError(KnowledgeError):
    message = "Some roles do not exist in this workspace."


class RolesOutsideKnowledgeBaseError(KnowledgeError):
    message = "A document can only be limited to roles that may read its knowledge base."


class PendingFileNotFoundError(KnowledgeError):
    message = "This uploaded file does not exist or is already part of a knowledge base."


class UnreadableFileError(KnowledgeError):
    """The reader could not read the file; `failure` says why."""

    def __init__(self, failure: str, message: str) -> None:
        super().__init__(message)
        self.failure = failure


class ExternalKnowledgeBaseError(KnowledgeError):
    message = "External knowledge bases have no documents or segments; their service holds the content."


class KnowledgeBaseRolesInUseError(KnowledgeError):
    """Narrowing a knowledge base's roles would leave documents limited to roles it no longer has."""

    def __init__(self, document_names: Sequence[str]) -> None:
        shown = ", ".join(document_names[:5]) + (", ..." if len(document_names) > 5 else "")
        super().__init__(f"Remove these roles from the documents first: {shown}.")
        self.document_names = tuple(document_names)


# ---------- ports ----------


class KnowledgeStore(Protocol):
    """Knowledge bases, documents, segments, and their read access, scoped by workspace.

    Every method filters by `workspace_id` and, below a knowledge base, by its id, and raises
    the matching `...NotFoundError` when a target is outside that scope. Each call is one
    transaction.

    Invariants kept atomically (the knowledge base row is locked with `SELECT ... FOR UPDATE`
    while access changes):
    - Every granted role is an app role of the same workspace (`UnknownRolesError`).
    - A document's own roles are a subset of its knowledge base's roles
      (`RolesOutsideKnowledgeBaseError`, `KnowledgeBaseRolesInUseError`).
    - Changing the embedding provider or model resets `embedding_dimension` and puts every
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

    def delete_knowledge_base(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> RemovedFiles:
        """Deletes its documents, segments, grants, and file rows."""
        ...

    def set_knowledge_base_roles(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, role_ids: Sequence[RoleId]
    ) -> KnowledgeBaseRecord: ...

    def grant_knowledge_base_roles(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, role_ids: Sequence[RoleId]
    ) -> KnowledgeBaseRecord:
        """Adds read access for `role_ids` and keeps every role already granted, of any app.

        Roles already granted are skipped. Raises `KnowledgeBaseNotFoundError` or `UnknownRolesError`
        (a role outside the workspace); nothing changes on failure.
        """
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

    def set_document_roles(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId, role_ids: Sequence[RoleId]
    ) -> DocumentRecord:
        """Empty `role_ids`: the document inherits the knowledge base's roles."""
        ...

    def delete_document(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId
    ) -> RemovedFiles: ...

    def requeue_document(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> DocumentRecord:
        """Back to `queued` and forget the indexed version, so the next indexing run does the work again."""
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

    def list_role_options(self, workspace_id: WorkspaceId) -> list[RoleOption]: ...


class EmbeddingProviders(Protocol):
    def availability(self, workspace_id: WorkspaceId, provider: str) -> EmbeddingAvailability:
        """Decided without calling the provider: a plugin exists and the workspace saved credentials."""
        ...


class IndexQueue(Protocol):
    def enqueue(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> None:
        """Ask a worker to index the document. Sent after the write that made it necessary commits."""
        ...


class AppKnowledgeStore(Protocol):
    def get_app_knowledge(self, workspace_id: WorkspaceId, app_id: AppId) -> AppKnowledge:
        """Raises `AppNotFoundError`. Defaults when the app has never been configured."""
        ...

    def set_app_knowledge(self, workspace_id: WorkspaceId, app_id: AppId, knowledge: AppKnowledge) -> AppKnowledge:
        """Replace the app's knowledge bases and settings in one transaction.

        Raises `AppNotFoundError`, or `KnowledgeBaseNotFoundError` when a knowledge base is not in the workspace.
        """
        ...


class ReaderAvailability(Protocol):
    def is_configured(self, kind: ReaderKind) -> bool:
        """Whether this install offers the reader (decided without calling it)."""
        ...

    def statuses(self) -> list[ReaderStatus]:
        """Every reader kind, whether it is installed, and whether it answers now (a short network check)."""
        ...
