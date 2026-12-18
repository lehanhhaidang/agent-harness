"""KnowledgeService hydrates live embedding progress only for documents currently embedding."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from enums.accounts import WorkspaceRole
from enums.knowledge import DocumentStatus
from libs.caller import AccountId, AdminCaller, WorkspaceId
from services.knowledge.contracts import DocumentId, DocumentRecord, IndexingProgress, KnowledgeBaseId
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


def test_list_and_get_document_hydrate_only_embedding_documents() -> None:
    docs = [
        _doc(DOC_EMBED, DocumentStatus.EMBEDDING),
        _doc(DOC_READY, DocumentStatus.READY),
        _doc(DOC_PARSE, DocumentStatus.PARSING),
    ]
    queried: list[list[DocumentId]] = []

    class FakeStore:
        def list_documents(self, ws: WorkspaceId, kb: KnowledgeBaseId) -> list[DocumentRecord]:
            del ws, kb
            return list(docs)

        def get_document(self, ws: WorkspaceId, kb: KnowledgeBaseId, doc_id: DocumentId) -> DocumentRecord:
            del ws, kb
            return next(d for d in docs if d.id == doc_id)

    class FakeProgress:
        def set(self, doc_id: DocumentId, done: int, total: int) -> None:
            del doc_id, done, total

        def clear(self, doc_id: DocumentId) -> None:
            del doc_id

        def get_many(self, doc_ids: Sequence[DocumentId]) -> dict[DocumentId, IndexingProgress]:
            queried.append(list(doc_ids))
            return {DOC_EMBED: IndexingProgress(done=400, total=1000)}

    service = KnowledgeService(
        store=cast(Any, FakeStore()),
        files=cast(Any, None),
        embeddings=cast(Any, None),
        index_queue=cast(Any, None),
        readers=cast(Any, None),
        progress=FakeProgress(),
    )

    listed = service.list_documents(CALLER, KB)
    assert queried == [[DOC_EMBED]]
    assert listed[0].progress == IndexingProgress(done=400, total=1000)
    assert listed[1].progress is None
    assert listed[2].progress is None

    single_ready = service.get_document(CALLER, KB, DOC_READY)
    assert single_ready.progress is None
    assert queried == [[DOC_EMBED]]  # no Redis call for non-embedding document

    single_embed = service.get_document(CALLER, KB, DOC_EMBED)
    assert single_embed.progress == IndexingProgress(done=400, total=1000)
    assert queried == [[DOC_EMBED], [DOC_EMBED]]
