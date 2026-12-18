"""KnowledgeService: live progress hydration, auto_index=False, cancel, delete, and reindex."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from enums.accounts import WorkspaceRole
from enums.knowledge import DocumentStatus
from libs.caller import AccountId, AdminCaller, WorkspaceId
from services.files.contracts import FileKey, StoredFile, Upload
from services.knowledge.contracts import (
    DocumentId,
    DocumentRecord,
    IndexingProgress,
    KnowledgeBaseId,
    KnowledgeBaseRecord,
    KnowledgeBaseSettings,
    NewDocument,
    ParentChildChunking,
    RemovedFiles,
)
from services.knowledge.service import KnowledgeService

WS = WorkspaceId(UUID(int=1))
KB = KnowledgeBaseId(UUID(int=2))
DOC_EMBED = DocumentId(UUID(int=3))
DOC_READY = DocumentId(UUID(int=4))
DOC_PARSE = DocumentId(UUID(int=5))
CALLER = AdminCaller(account_id=AccountId(UUID(int=9)), workspace_id=WS, role=WorkspaceRole.ADMIN)


def _doc(doc_id: DocumentId, status: DocumentStatus) -> DocumentRecord:
    return DocumentRecord(
        id=doc_id,
        knowledge_base_id=KB,
        name="book.pdf",
        extension="pdf",
        size_bytes=1024,
        status=status,
        error=None,
        enabled=True,
        char_count=0,
        segment_count=0,
        created_at=datetime(2026, 12, 18, tzinfo=UTC),
    )


@dataclass
class _FakeKnowledgeEnv:
    docs: list[DocumentRecord] = field(default_factory=list)
    live_progress: dict[DocumentId, IndexingProgress] = field(default_factory=dict)
    queried_progress: list[list[DocumentId]] = field(default_factory=list)
    added: list[NewDocument] = field(default_factory=list)
    queued: list[DocumentId] = field(default_factory=list)
    cancel_requests: list[DocumentId] = field(default_factory=list)
    cancel_clears: list[DocumentId] = field(default_factory=list)
    progress_clears: list[DocumentId] = field(default_factory=list)

    def store_upload(self, caller: AdminCaller, upload: Upload) -> StoredFile:
        return StoredFile(
            workspace_id=caller.workspace_id,
            key=FileKey("k"),
            filename=upload.filename,
            extension="txt",
            size_bytes=len(upload.data),
            content_hash="h",
        )

    def delete(self, keys: Sequence[FileKey]) -> None:
        del keys

    def get_knowledge_base(self, ws: WorkspaceId, kb: KnowledgeBaseId) -> KnowledgeBaseRecord:
        del ws, kb
        return KnowledgeBaseRecord(
            id=KB,
            settings=KnowledgeBaseSettings(name="Books"),
            embedding_dimension=None,
            document_count=len(self.docs),
            created_at=datetime(2026, 12, 18, tzinfo=UTC),
        )

    def update_knowledge_base(
        self, ws: WorkspaceId, kb: KnowledgeBaseId, settings: KnowledgeBaseSettings
    ) -> KnowledgeBaseRecord:
        del ws, kb
        return KnowledgeBaseRecord(
            id=KB,
            settings=settings,
            embedding_dimension=None,
            document_count=len(self.docs),
            created_at=datetime(2026, 12, 18, tzinfo=UTC),
        )

    def is_configured(self, kind: object) -> bool:
        del kind
        return True

    def list_documents(self, ws: WorkspaceId, kb: KnowledgeBaseId) -> list[DocumentRecord]:
        del ws, kb
        return list(self.docs)

    def get_document(self, ws: WorkspaceId, kb: KnowledgeBaseId, doc_id: DocumentId) -> DocumentRecord:
        del ws, kb
        return next(d for d in self.docs if d.id == doc_id)

    def add_document(self, ws: WorkspaceId, kb: KnowledgeBaseId, document: NewDocument) -> DocumentRecord:
        del ws, kb
        self.added.append(document)
        return _doc(DOC_EMBED, document.status)

    def cancel_document(self, ws: WorkspaceId, kb: KnowledgeBaseId, doc_id: DocumentId) -> DocumentRecord:
        del ws, kb
        return _doc(doc_id, DocumentStatus.CANCELLED)

    def requeue_document(self, ws: WorkspaceId, kb: KnowledgeBaseId, doc_id: DocumentId) -> DocumentRecord:
        del ws, kb
        return _doc(doc_id, DocumentStatus.QUEUED)

    def delete_document(self, ws: WorkspaceId, kb: KnowledgeBaseId, doc_id: DocumentId) -> RemovedFiles:
        del ws, kb, doc_id
        return RemovedFiles(keys=(FileKey("k"),))

    def enqueue(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> None:
        del workspace_id, kb_id
        self.queued.append(doc_id)

    def set(self, doc_id: DocumentId, done: int, total: int) -> None:
        del doc_id, done, total

    def clear(self, doc_id: DocumentId) -> None:
        self.progress_clears.append(doc_id)

    def get_many(self, doc_ids: Sequence[DocumentId]) -> dict[DocumentId, IndexingProgress]:
        self.queried_progress.append(list(doc_ids))
        return {doc_id: self.live_progress[doc_id] for doc_id in doc_ids if doc_id in self.live_progress}

    def request_cancel(self, doc_id: DocumentId) -> None:
        self.cancel_requests.append(doc_id)

    def is_cancelled(self, doc_id: DocumentId) -> bool:
        del doc_id
        return False

    def clear_cancel(self, doc_id: DocumentId) -> None:
        self.cancel_clears.append(doc_id)

    def service(self) -> KnowledgeService:
        return KnowledgeService(
            store=cast(Any, self),
            files=cast(Any, self),
            embeddings=cast(Any, None),
            index_queue=self,
            readers=cast(Any, self),
            progress=self,
            cancels=self,
        )


def test_list_and_get_document_hydrate_only_embedding_documents() -> None:
    env = _FakeKnowledgeEnv(
        docs=[
            _doc(DOC_EMBED, DocumentStatus.EMBEDDING),
            _doc(DOC_READY, DocumentStatus.READY),
            _doc(DOC_PARSE, DocumentStatus.PARSING),
        ],
        live_progress={DOC_EMBED: IndexingProgress(done=400, total=1000)},
    )
    service = env.service()

    listed = service.list_documents(CALLER, KB)
    assert env.queried_progress == [[DOC_EMBED]]
    assert listed[0].progress == IndexingProgress(done=400, total=1000)
    assert listed[1].progress is None
    assert listed[2].progress is None

    assert service.get_document(CALLER, KB, DOC_READY).progress is None
    assert env.queried_progress == [[DOC_EMBED]]

    assert service.get_document(CALLER, KB, DOC_EMBED).progress == IndexingProgress(done=400, total=1000)
    assert env.queried_progress == [[DOC_EMBED], [DOC_EMBED]]


def test_upload_auto_index_false_cancel_delete_and_reindex_lifecycle() -> None:
    env = _FakeKnowledgeEnv()
    service = env.service()

    pending = service.upload(CALLER, KB, Upload("book.txt", b"hello"), auto_index=False)
    assert pending.status is DocumentStatus.PENDING
    assert env.added[0].status is DocumentStatus.PENDING
    assert env.queued == []

    cancelled = service.cancel_document(CALLER, KB, DOC_EMBED)
    assert cancelled.status is DocumentStatus.CANCELLED
    assert env.cancel_requests == [DOC_EMBED]
    assert env.progress_clears == [DOC_EMBED]

    requeued = service.reindex_document(CALLER, KB, DOC_EMBED)
    assert requeued.status is DocumentStatus.QUEUED
    assert env.cancel_clears == [DOC_EMBED]
    assert env.queued == [DOC_EMBED]

    service.delete_document(CALLER, KB, DOC_EMBED)
    assert env.cancel_requests == [DOC_EMBED, DOC_EMBED]
    assert env.progress_clears == [DOC_EMBED, DOC_EMBED]


def test_update_allows_switching_chunk_mode_and_skips_pending_or_cancelled_docs() -> None:
    env = _FakeKnowledgeEnv(
        docs=[
            _doc(DOC_READY, DocumentStatus.READY),
            _doc(DOC_EMBED, DocumentStatus.PENDING),
            _doc(DOC_PARSE, DocumentStatus.CANCELLED),
        ]
    )
    service = env.service()

    updated = service.update(CALLER, KB, KnowledgeBaseSettings(name="Books", chunking=ParentChildChunking()))

    assert isinstance(updated.settings.chunking, ParentChildChunking)
    assert env.queued == [DOC_READY]
    assert env.cancel_clears == [DOC_READY]
