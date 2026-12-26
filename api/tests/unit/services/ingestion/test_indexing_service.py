"""Indexing service outcomes without a database: busy, gone, unchanged, and failures with messages."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from uuid import UUID

import pytest

from domain.ingestion.chunking import Section
from enums.knowledge import DocumentStatus, ReaderKind
from enums.providers import ProviderErrorKind
from libs.caller import WorkspaceId
from services.embeddings.contracts import (
    EmbeddedTexts,
    EmbeddingCancelledError,
    EmbeddingError,
    EmbedDocumentsRequest,
)
from services.files.contracts import FileKey, StoredFileMissingError
from services.ingestion.contracts import DocumentReader, ExtractedDocument
from services.ingestion.indexing import (
    FILE_MISSING,
    LOST_WORKERS,
    READER_UNAVAILABLE,
    IndexedDocument,
    IndexingService,
    IndexJob,
    IndexOutcome,
)
from services.knowledge.contracts import (
    DocumentId,
    EmbeddingChoice,
    GeneralChunking,
    IndexingProgress,
    KnowledgeBaseId,
)

WS, KB, DOC = WorkspaceId(UUID(int=1)), KnowledgeBaseId(UUID(int=2)), DocumentId(UUID(int=3))
JOB = IndexJob(
    workspace_id=WS,
    knowledge_base_id=KB,
    document_id=DOC,
    file_key=FileKey("files/x/y.txt"),
    extension="txt",
    content_hash="h",
    status=DocumentStatus.QUEUED,
    indexed_version=None,
    chunking=GeneralChunking(),
    embedding=EmbeddingChoice("fake", "m"),
    reader=ReaderKind.BUILTIN,
    reader_fallback=False,
)


@dataclass
class Fakes:
    job: IndexJob | None = JOB
    statuses: list[DocumentStatus] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    saved: list[IndexedDocument] = field(default_factory=list)
    lock_free: bool = True
    readers: dict[ReaderKind, DocumentReader] = field(default_factory=dict)
    embed_error: EmbeddingError | None = None
    file_missing: bool = False
    cancelled: bool = False
    cancel_on_embed: bool = False
    progress_updates: list[tuple[DocumentId, int, int]] = field(default_factory=list)
    progress_clears: list[DocumentId] = field(default_factory=list)
    cancel_clears: list[DocumentId] = field(default_factory=list)
    embedded: list[str] = field(default_factory=list)
    lost: int = 0

    # store
    def load_job(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> IndexJob | None:
        return self.job

    def set_status(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId, status: DocumentStatus
    ) -> None:
        self.statuses.append(status)

    def fail(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId, message: str) -> None:
        self.failures.append(message)

    def save(self, job: IndexJob, result: IndexedDocument) -> bool:
        self.saved.append(result)
        return True

    # lock
    def acquire(self, doc_id: DocumentId) -> "Fakes | None":
        return self if self.lock_free else None

    def release(self) -> None:
        return None

    def break_lock(self, doc_id: DocumentId) -> None:
        del doc_id
        self.lock_free = True

    # lost workers
    def add(self, doc_id: DocumentId) -> int:
        del doc_id
        self.lost += 1
        return self.lost

    def forget(self, doc_id: DocumentId) -> None:
        del doc_id
        self.lost = 0

    # files
    def load(self, key: FileKey) -> bytes:
        if self.file_missing:
            raise StoredFileMissingError
        return b"text"

    # readers
    def find(self, kind: ReaderKind) -> DocumentReader | None:
        return self.readers.get(kind)

    # progress
    def set(self, doc_id: DocumentId, done: int, total: int) -> None:
        self.progress_updates.append((doc_id, done, total))

    def clear(self, doc_id: DocumentId) -> None:
        self.progress_clears.append(doc_id)

    def get_many(self, doc_ids: Sequence[DocumentId]) -> dict[DocumentId, IndexingProgress]:
        return {}

    # cancels
    def request_cancel(self, doc_id: DocumentId) -> None:
        del doc_id
        self.cancelled = True

    def is_cancelled(self, doc_id: DocumentId) -> bool:
        del doc_id
        return self.cancelled

    def clear_cancel(self, doc_id: DocumentId) -> None:
        self.cancelled = False
        self.cancel_clears.append(doc_id)

    # embedder
    def embed_documents(self, request: EmbedDocumentsRequest) -> EmbeddedTexts:
        self.embedded.extend(request.texts)
        if request.on_progress is not None:
            request.on_progress(0, len(request.texts))
        if self.cancel_on_embed:
            self.cancelled = True
        if request.should_cancel is not None and request.should_cancel():
            raise EmbeddingCancelledError
        if self.embed_error:
            raise self.embed_error
        if request.on_progress is not None:
            request.on_progress(len(request.texts), len(request.texts))
        return EmbeddedTexts(vectors=[(1.0, 0.0)] * len(request.texts), billed_tokens=5, cached=0)

    def service(self) -> IndexingService:
        return IndexingService(
            store=self,
            locks=self,
            files=self,
            readers=self,
            embedder=self,
            progress=self,
            cancels=self,
            lost_workers=self,
        )


class OneSection:
    def read(self, extension: str, data: bytes) -> ExtractedDocument:
        return ExtractedDocument(sections=(Section("Nhân viên được nghỉ phép 12 ngày mỗi năm."),))


def run(fakes: Fakes) -> IndexOutcome:
    return fakes.service().index(WS, KB, DOC)


def test_indexes_and_walks_through_the_statuses() -> None:
    fakes = Fakes(readers={ReaderKind.BUILTIN: OneSection()})

    assert run(fakes) is IndexOutcome.INDEXED
    assert fakes.statuses == [DocumentStatus.PARSING, DocumentStatus.CHUNKING, DocumentStatus.EMBEDDING]
    [saved] = fakes.saved
    assert saved.embedding_tokens == 5
    assert saved.version == JOB.version


@pytest.mark.parametrize(
    ("fakes", "outcome"),
    [
        (Fakes(lock_free=False), IndexOutcome.BUSY),
        (Fakes(job=None), IndexOutcome.GONE),
        (Fakes(job=replace(JOB, status=DocumentStatus.READY, indexed_version=JOB.version)), IndexOutcome.UNCHANGED),
    ],
    ids=["busy", "gone", "unchanged"],
)
def test_nothing_is_done(fakes: Fakes, outcome: IndexOutcome) -> None:
    assert run(fakes) is outcome
    assert (fakes.statuses, fakes.saved) == ([], [])


def test_failures_leave_a_message() -> None:
    missing_reader = Fakes(job=replace(JOB, reader=ReaderKind.DOCLING))
    assert run(missing_reader) is IndexOutcome.FAILED
    assert missing_reader.failures == [READER_UNAVAILABLE]

    missing_file = Fakes(readers={ReaderKind.BUILTIN: OneSection()}, file_missing=True)
    assert run(missing_file) is IndexOutcome.FAILED
    assert missing_file.failures == [FILE_MISSING]

    quota = Fakes(
        readers={ReaderKind.BUILTIN: OneSection()}, embed_error=EmbeddingError(ProviderErrorKind.QUOTA, "No credit.")
    )
    assert run(quota) is IndexOutcome.FAILED
    assert quota.failures == ["No credit."]


def test_fallback_to_the_built_in_reader_when_allowed() -> None:
    fakes = Fakes(
        job=replace(JOB, reader=ReaderKind.DOCLING, reader_fallback=True), readers={ReaderKind.BUILTIN: OneSection()}
    )

    assert run(fakes) is IndexOutcome.INDEXED


def test_the_version_changes_with_the_embedding_model_and_the_file() -> None:
    assert replace(JOB, embedding=EmbeddingChoice("fake", "other")).version != JOB.version
    assert replace(JOB, content_hash="other").version != JOB.version
    assert replace(JOB, status=DocumentStatus.ERROR).version == JOB.version


def test_the_section_name_is_searched_but_the_content_stays_the_original_text() -> None:
    class Article:
        def read(self, extension: str, data: bytes) -> ExtractedDocument:
            del extension, data
            body = "Mức phạt là tám phần trăm. " * 30
            return ExtractedDocument(sections=(Section(f"Điều 7. Phạt vi phạm\n{body}"),))

    fakes = Fakes(readers={ReaderKind.BUILTIN: Article()})

    assert run(fakes) is IndexOutcome.INDEXED
    second = fakes.saved[0].segments[1]
    assert second.heading == "Điều 7. Phạt vi phạm"
    assert "Điều 7" not in second.content
    assert fakes.saved[0].tokens[second.id][:2] == ["điều", "7"]
    assert fakes.embedded[1] == f"Điều 7. Phạt vi phạm\n{second.content}"


def test_progress_updates_during_embedding_and_clears_on_completion() -> None:
    fakes = Fakes(readers={ReaderKind.BUILTIN: OneSection()})

    assert run(fakes) is IndexOutcome.INDEXED
    assert fakes.progress_updates == [(DOC, 0, 1), (DOC, 1, 1)]
    assert fakes.progress_clears == [DOC]


def test_transient_embedding_error_returns_retry_and_preserves_progress_when_allowed() -> None:
    fakes = Fakes(
        readers={ReaderKind.BUILTIN: OneSection()},
        embed_error=EmbeddingError(ProviderErrorKind.RATE_LIMIT, "Rate limited."),
    )

    outcome = fakes.service().index(WS, KB, DOC, allow_transient_retry=True)

    assert outcome is IndexOutcome.RETRY
    assert fakes.failures == []
    assert fakes.progress_updates == [(DOC, 0, 1)]
    assert fakes.progress_clears == []


def test_transient_embedding_error_fails_and_clears_progress_on_final_attempt() -> None:
    fakes = Fakes(
        readers={ReaderKind.BUILTIN: OneSection()},
        embed_error=EmbeddingError(ProviderErrorKind.RATE_LIMIT, "Rate limited."),
    )

    outcome = fakes.service().index(WS, KB, DOC, allow_transient_retry=False)

    assert outcome is IndexOutcome.FAILED
    assert fakes.failures == ["Rate limited."]
    assert fakes.progress_clears == [DOC]


def test_permanent_embedding_error_fails_even_when_transient_retry_is_allowed() -> None:
    fakes = Fakes(
        readers={ReaderKind.BUILTIN: OneSection()},
        embed_error=EmbeddingError(ProviderErrorKind.QUOTA, "No credit."),
    )

    outcome = fakes.service().index(WS, KB, DOC, allow_transient_retry=True)

    assert outcome is IndexOutcome.FAILED
    assert fakes.failures == ["No credit."]
    assert fakes.progress_clears == [DOC]


def test_cancelled_before_start_or_mid_embedding_stops_cleanly() -> None:
    before = Fakes(readers={ReaderKind.BUILTIN: OneSection()}, cancelled=True)
    assert run(before) is IndexOutcome.CANCELLED
    assert before.statuses == [DocumentStatus.CANCELLED]
    assert before.saved == []
    assert before.cancel_clears == [DOC]

    mid = Fakes(readers={ReaderKind.BUILTIN: OneSection()}, cancel_on_embed=True)
    assert run(mid) is IndexOutcome.CANCELLED
    assert mid.statuses[-1] is DocumentStatus.CANCELLED
    assert mid.saved == []
    assert mid.progress_clears == [DOC]
    assert mid.cancel_clears == [DOC]


def test_pending_document_is_left_alone_by_indexer() -> None:
    fakes = Fakes(job=replace(JOB, status=DocumentStatus.PENDING), readers={ReaderKind.BUILTIN: OneSection()})
    assert run(fakes) is IndexOutcome.UNCHANGED
    assert fakes.statuses == []
    assert fakes.saved == []


def test_a_document_whose_worker_died_is_tried_once_more_although_its_lock_is_still_held() -> None:
    fakes = Fakes(readers={ReaderKind.BUILTIN: OneSection()}, lock_free=False)

    assert fakes.service().take_over(WS, KB, DOC)
    assert run(fakes) is IndexOutcome.INDEXED
    assert (fakes.failures, fakes.lost) == ([], 0)


def test_a_document_that_stops_the_worker_twice_fails_and_can_be_indexed_again() -> None:
    fakes = Fakes(readers={ReaderKind.BUILTIN: OneSection()}, lock_free=False)

    assert [fakes.service().take_over(WS, KB, DOC) for _ in range(2)] == [True, False]
    assert (fakes.failures, fakes.saved, fakes.lost) == ([LOST_WORKERS], [], 0)

    assert run(fakes) is IndexOutcome.INDEXED
