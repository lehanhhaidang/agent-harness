"""Indexing service outcomes without a database: busy, gone, unchanged, and failures with messages."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from uuid import UUID

import pytest

from domain.ingestion.chunking import Section
from enums.knowledge import DocumentStatus, ReaderKind
from enums.providers import ProviderErrorKind
from libs.caller import WorkspaceId
from services.embeddings.contracts import EmbeddedTexts, EmbeddingError
from services.files.contracts import FileKey, StoredFileMissingError
from services.ingestion.contracts import DocumentReader, ExtractedDocument
from services.ingestion.indexing import (
    FILE_MISSING,
    READER_UNAVAILABLE,
    IndexedDocument,
    IndexingService,
    IndexJob,
    IndexOutcome,
)
from services.knowledge.contracts import DocumentId, EmbeddingChoice, GeneralChunking, KnowledgeBaseId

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

    # files
    def load(self, key: FileKey) -> bytes:
        if self.file_missing:
            raise StoredFileMissingError
        return b"text"

    # readers
    def find(self, kind: ReaderKind) -> DocumentReader | None:
        return self.readers.get(kind)

    # embedder
    def embed_documents(
        self,
        workspace_id: WorkspaceId,
        provider: str,
        model: str,
        texts: Sequence[str],
        knowledge_base_id: UUID | None = None,
    ) -> EmbeddedTexts:
        if self.embed_error:
            raise self.embed_error
        return EmbeddedTexts(vectors=[(1.0, 0.0)] * len(texts), billed_tokens=5, cached=0)

    def service(self) -> IndexingService:
        return IndexingService(store=self, locks=self, files=self, readers=self, embedder=self)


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
