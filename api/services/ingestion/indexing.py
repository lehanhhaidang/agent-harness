"""Indexing one document: read, prepare, embed, and store its segments and search index.

Status runs `queued` → `parsing` → `chunking` → `embedding` → `ready`, or `error` with a message
safe to show to the admin. A knowledge base without an embedding model indexes full text only
and the document carries the `no_embedding_model` warning.

Invariants:
- Idempotent per document version: a `ready` document whose fingerprint (file, chunking, reader,
  embedding) has not changed is left alone, so redelivered tasks do nothing.
- One indexer per document at a time (a lock); a busy document is reported, not waited for.
- Segments and their index rows are replaced in one transaction, after all network calls
  (embedding) are done, so a reader never sees half of a document.
- A worker that died does not leave its document mid-way: the redelivered task takes over, and after
  `MAX_LOST_WORKERS` deaths the document fails, so a file that stops the server is not read forever.
- A file or settings change during indexing is detected at save time; the stale result is
  discarded and the document stays queued for the newer request.
"""

import hashlib
import json
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from domain.ingestion.chunking import Chunk, ParentChunk
from domain.ingestion.headings import with_heading
from domain.ingestion.tokens import tokenize
from enums.knowledge import DocumentStatus, ReaderKind
from libs.caller import WorkspaceId
from libs.ids import new_id
from services.embeddings.contracts import (
    EmbeddedTexts,
    EmbeddingCancelledError,
    EmbeddingError,
    EmbeddingUnavailableError,
    EmbedDocumentsRequest,
)
from services.files.contracts import FileKey, StoredFileMissingError
from services.ingestion.contracts import DocumentReader, IndexWarning, ReadError
from services.ingestion.preparation import PreparedDocument, prepare
from services.knowledge.contracts import (
    ChunkSettings,
    DocumentId,
    EmbeddingChoice,
    IndexingCancelStore,
    IndexingProgressStore,
    KnowledgeBaseId,
)

SPLITTER_VERSION = 2
"""Raised when the same file and settings give other chunks. A `ready` document keeps the chunks it has and
stays searchable; it changes when it is indexed again (2: chunks follow headings, spec P1-later-05)."""

# ---------- records ----------


@dataclass(frozen=True, slots=True)
class IndexJob:
    """What indexing needs, loaded fresh from the database (never from the task payload)."""

    workspace_id: WorkspaceId
    knowledge_base_id: KnowledgeBaseId
    document_id: DocumentId
    file_key: FileKey
    extension: str
    content_hash: str
    status: DocumentStatus
    indexed_version: str | None
    chunking: ChunkSettings
    embedding: EmbeddingChoice
    reader: ReaderKind
    reader_fallback: bool

    @property
    def version(self) -> str:
        """Fingerprint of everything that decides the result; changing any of it means indexing again."""
        payload = {
            "file": self.content_hash,
            "chunking": repr(self.chunking),
            "splitter": SPLITTER_VERSION,
            "reader": self.reader.value,
            "embedding": [self.embedding.provider, self.embedding.model],
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class SegmentDraft:
    id: UUID
    parent_id: UUID | None
    position: int
    content: str
    page: int | None
    searchable: bool
    """True for the units that are embedded and keyword-indexed (general chunks, child chunks)."""
    heading: str = ""
    """Path of the section, such as "Chapter 1 > Leave"; empty outside any section."""

    @property
    def search_text(self) -> str:
        """What is embedded and keyword-indexed, so a chunk is also found by the name of its section."""
        return with_heading(self.heading, self.content)


@dataclass(frozen=True, slots=True)
class IndexedDocument:
    """Everything one indexing run writes, in one transaction."""

    version: str
    segments: tuple[SegmentDraft, ...]
    tokens: dict[UUID, list[str]]
    """Keyword tokens per searchable segment."""
    vectors: dict[UUID, tuple[float, ...]] = field(default_factory=dict)
    """Embedding per searchable segment; empty when the knowledge base has no embedding model."""
    char_count: int = 0
    embedding_tokens: int = 0
    warnings: tuple[str, ...] = ()


class IndexOutcome(StrEnum):
    INDEXED = "indexed"
    UNCHANGED = "unchanged"
    """Already `ready` at this version; nothing done."""
    FAILED = "failed"
    """The document is now `error` with a message."""
    BUSY = "busy"
    """Another indexer holds the document; the caller retries later."""
    RETRY = "retry"
    """A transient provider failure exhausted in-process retries; the caller retries later."""
    CANCELLED = "cancelled"
    """Stopped before completion because an admin cancelled or deleted the document."""
    GONE = "gone"
    """The document no longer exists."""
    STALE = "stale"
    """The file or settings changed meanwhile; the result was discarded."""


# ---------- ports ----------


class IndexStore(Protocol):
    """Document state and the search index. Every method filters by workspace and knowledge base."""

    def load_job(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> IndexJob | None: ...

    def set_status(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId, status: DocumentStatus
    ) -> None: ...

    def fail(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId, message: str) -> None:
        """Status `error` with `message`; previous segments stay searchable."""
        ...

    def save(self, job: IndexJob, result: IndexedDocument) -> bool:
        """Replace the document's segments and index rows and mark it `ready`, in one transaction.

        Returns False, writing nothing, when the document is gone or its current version no
        longer equals `result.version`. Sets the knowledge base's embedding dimension on first
        use and rebuilds the index column when the dimension changed.
        """
        ...


class DocumentLock(Protocol):
    def acquire(self, doc_id: DocumentId) -> "LockHandle | None":
        """A held lock, or None when another indexer holds it."""
        ...

    def break_lock(self, doc_id: DocumentId) -> None:
        """Free a lock whose holder is known to be dead."""
        ...


class LostWorkerStore(Protocol):
    def add(self, doc_id: DocumentId) -> int:
        """Count one more worker that died indexing the document, and return how many there were."""
        ...

    def forget(self, doc_id: DocumentId) -> None: ...


class LockHandle(Protocol):
    def release(self) -> None: ...


class StoredFiles(Protocol):
    def load(self, key: FileKey) -> bytes:
        """Raises `StoredFileMissingError`."""
        ...


class DocumentEmbedder(Protocol):
    def embed_documents(self, request: EmbedDocumentsRequest) -> EmbeddedTexts:
        """Raises `EmbeddingUnavailableError` or `EmbeddingError`."""
        ...


class ReaderCatalog(Protocol):
    def find(self, kind: ReaderKind) -> DocumentReader | None:
        """The reader, or None when it is not configured on this install."""
        ...


# ---------- service ----------

READER_UNAVAILABLE = "The chosen reader is not available on this install. Choose another reader or enable the fallback."
FILE_MISSING = "The uploaded file is missing from storage. Upload it again."
MAX_LOST_WORKERS = 2
LOST_WORKERS = "The server stopped twice while indexing this document. Split the file, or try indexing it again."
UNEXPECTED_FAILURE = "Indexing failed unexpectedly. Try indexing the document again."


@dataclass(frozen=True, slots=True)
class IndexingService:
    store: IndexStore
    locks: DocumentLock
    files: StoredFiles
    readers: ReaderCatalog
    embedder: DocumentEmbedder
    progress: IndexingProgressStore | None = None
    cancels: IndexingCancelStore | None = None
    lost_workers: LostWorkerStore | None = None

    def index(
        self,
        workspace_id: WorkspaceId,
        kb_id: KnowledgeBaseId,
        doc_id: DocumentId,
        *,
        allow_transient_retry: bool = False,
    ) -> IndexOutcome:
        handle = self.locks.acquire(doc_id)
        if handle is None:
            return IndexOutcome.BUSY
        try:
            return self._index(workspace_id, kb_id, doc_id, allow_transient_retry=allow_transient_retry)
        finally:
            handle.release()

    def take_over(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> bool:
        """Called before `index` when the task's previous worker died. False: it died too often, and the document is
        now `error`."""
        self.locks.break_lock(doc_id)
        if self.lost_workers is None or self.lost_workers.add(doc_id) < MAX_LOST_WORKERS:
            return True
        self.store.fail(workspace_id, kb_id, doc_id, LOST_WORKERS)
        self._clear_runtime(doc_id)
        return False

    def fail_unexpectedly(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> None:
        """Called by the task adapter after an unexpected error, so the document never stays mid-way."""
        self.store.fail(workspace_id, kb_id, doc_id, UNEXPECTED_FAILURE)
        self._clear_runtime(doc_id)

    def _index(
        self,
        workspace_id: WorkspaceId,
        kb_id: KnowledgeBaseId,
        doc_id: DocumentId,
        *,
        allow_transient_retry: bool = False,
    ) -> IndexOutcome:
        job = self.store.load_job(workspace_id, kb_id, doc_id)
        skipped = self._skip_outcome(workspace_id, kb_id, doc_id, job)
        if skipped is not None:
            return skipped
        assert job is not None
        built = self._run_build(job, allow_transient_retry=allow_transient_retry)
        if isinstance(built, IndexOutcome):
            return built
        if self._is_cancelled(doc_id):
            self._finish_cancelled(workspace_id, kb_id, doc_id)
            return IndexOutcome.CANCELLED
        saved = self.store.save(job, built)
        self._clear_runtime(doc_id)
        return IndexOutcome.INDEXED if saved else IndexOutcome.STALE

    def _skip_outcome(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId, job: IndexJob | None
    ) -> IndexOutcome | None:
        if job is None:
            self._clear_runtime(doc_id)
            return IndexOutcome.GONE
        if job.status is DocumentStatus.PENDING:
            self._clear_runtime(doc_id)
            return IndexOutcome.UNCHANGED
        if job.status is DocumentStatus.CANCELLED or self._is_cancelled(doc_id):
            self._finish_cancelled(workspace_id, kb_id, doc_id)
            return IndexOutcome.CANCELLED
        if job.status is DocumentStatus.READY and job.indexed_version == job.version:
            self._clear_runtime(doc_id)
            return IndexOutcome.UNCHANGED
        return None

    def _run_build(self, job: IndexJob, *, allow_transient_retry: bool) -> IndexedDocument | IndexOutcome:
        ids = (job.workspace_id, job.knowledge_base_id, job.document_id)
        try:
            return self._build(job)
        except EmbeddingCancelledError:
            self._finish_cancelled(*ids)
            return IndexOutcome.CANCELLED
        except EmbeddingError as error:
            if allow_transient_retry and error.retryable:
                return IndexOutcome.RETRY
            message = error.message
        except (ReadError, EmbeddingUnavailableError) as error:
            message = error.message
        except StoredFileMissingError:
            message = FILE_MISSING
        except _ReaderUnavailableError:
            message = READER_UNAVAILABLE
        self.store.fail(*ids, message)
        self._clear_runtime(job.document_id)
        return IndexOutcome.FAILED

    def _is_cancelled(self, doc_id: DocumentId) -> bool:
        return self.cancels is not None and self.cancels.is_cancelled(doc_id)

    def _check_cancelled(self, doc_id: DocumentId) -> None:
        if self._is_cancelled(doc_id):
            raise EmbeddingCancelledError

    def _finish_cancelled(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> None:
        self.store.set_status(workspace_id, kb_id, doc_id, DocumentStatus.CANCELLED)
        self._clear_runtime(doc_id)

    def _clear_runtime(self, doc_id: DocumentId) -> None:
        if self.progress is not None:
            self.progress.clear(doc_id)
        if self.cancels is not None:
            self.cancels.clear_cancel(doc_id)
        if self.lost_workers is not None:
            self.lost_workers.forget(doc_id)

    def _build(self, job: IndexJob) -> IndexedDocument:
        ids = (job.workspace_id, job.knowledge_base_id, job.document_id)
        self._check_cancelled(job.document_id)
        self.store.set_status(*ids, DocumentStatus.PARSING)
        extracted = self._reader(job).read(job.extension, self.files.load(job.file_key))
        self._check_cancelled(job.document_id)
        self.store.set_status(*ids, DocumentStatus.CHUNKING)
        prepared = prepare(extracted, job.chunking)
        segments = _drafts(prepared)
        searchable = [s for s in segments if s.searchable]
        tokens = {s.id: tokenize(s.search_text) for s in searchable}
        warnings = [w.value for w in prepared.warnings]
        if job.embedding.provider is None or job.embedding.model is None:
            warnings.append(IndexWarning.NO_EMBEDDING_MODEL.value)
            return IndexedDocument(job.version, segments, tokens, {}, prepared.char_count, 0, tuple(warnings))
        self._check_cancelled(job.document_id)
        self.store.set_status(*ids, DocumentStatus.EMBEDDING)
        on_progress = (
            (lambda done, total: self.progress.set(job.document_id, done, total)) if self.progress is not None else None
        )
        embedded = self.embedder.embed_documents(
            EmbedDocumentsRequest(
                workspace_id=job.workspace_id,
                provider=job.embedding.provider,
                model=job.embedding.model,
                texts=[s.search_text for s in searchable],
                knowledge_base_id=job.knowledge_base_id,
                on_progress=on_progress,
                should_cancel=lambda: self._is_cancelled(job.document_id),
            )
        )
        vectors = {s.id: v for s, v in zip(searchable, embedded.vectors, strict=True)}
        return IndexedDocument(
            job.version, segments, tokens, vectors, prepared.char_count, embedded.billed_tokens, tuple(warnings)
        )

    def _reader(self, job: IndexJob) -> DocumentReader:
        reader = self.readers.find(job.reader)
        if reader is not None:
            return reader
        fallback = self.readers.find(ReaderKind.BUILTIN) if job.reader_fallback else None
        if fallback is None:
            raise _ReaderUnavailableError
        return fallback


class _ReaderUnavailableError(Exception):
    pass


def _drafts(prepared: PreparedDocument) -> tuple[SegmentDraft, ...]:
    """Segment rows in order: general chunks are searchable; in parent-child mode only children are."""
    drafts: list[SegmentDraft] = []
    for chunk in prepared.chunks:
        if isinstance(chunk, Chunk):
            drafts.append(SegmentDraft(new_id(), None, len(drafts) + 1, chunk.content, chunk.page, True, chunk.heading))
            continue
        drafts.extend(_parent_and_children(chunk, len(drafts)))
    return tuple(drafts)


def _parent_and_children(parent: ParentChunk, offset: int) -> list[SegmentDraft]:
    parent_id = new_id()
    rows = [SegmentDraft(parent_id, None, offset + 1, parent.content, parent.page, False, parent.heading)]
    for child in parent.children:
        position = offset + len(rows) + 1
        rows.append(SegmentDraft(new_id(), parent_id, position, child.content, parent.page, True, child.heading))
    return rows
