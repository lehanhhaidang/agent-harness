"""SQL implementation of `IndexStore`: document status, segments, and the per-knowledge-base search index.

`save` runs in one transaction with the document row locked (`SELECT ... FOR UPDATE`): it checks
that the document still exists at the version that was indexed, replaces the segments (their
index rows go with them through `ON DELETE CASCADE`), writes the new index rows, and marks the
document `ready`. A changed file or settings fail the version check, so a stale run writes
nothing.
"""

import hashlib

from sqlalchemy import Update, delete, insert, select, update
from sqlalchemy.orm import Session, sessionmaker

from adapters.vector_store import pgvector_index
from enums.knowledge import DocumentStatus
from libs.caller import WorkspaceId
from models import Document, DocumentGraph, KnowledgeBase, Segment, UploadedFile
from repositories.knowledge.knowledge_repository import knowledge_base_settings
from services.files.contracts import FileKey
from services.ingestion.indexing import IndexedDocument, IndexJob
from services.knowledge.contracts import DocumentId, KnowledgeBaseId


class SqlIndexStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def load_job(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> IndexJob | None:
        with self._sessions() as session:
            return _job(session, workspace_id, kb_id, doc_id, lock=False)

    def set_status(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId, status: DocumentStatus
    ) -> None:
        with self._sessions.begin() as session:
            session.execute(_scoped_update(workspace_id, kb_id, doc_id).values(status=status))

    def fail(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId, message: str) -> None:
        with self._sessions.begin() as session:
            session.execute(
                _scoped_update(workspace_id, kb_id, doc_id).values(status=DocumentStatus.ERROR, error=message)
            )

    def save(self, job: IndexJob, result: IndexedDocument) -> bool:
        with self._sessions.begin() as session:
            current = _job(session, job.workspace_id, job.knowledge_base_id, job.document_id, lock=True)
            if current is None or current.status is DocumentStatus.CANCELLED or current.version != result.version:
                return False
            _write_index(session, job, result)
            session.execute(
                _scoped_update(job.workspace_id, job.knowledge_base_id, job.document_id).values(
                    status=DocumentStatus.READY,
                    error=None,
                    char_count=result.char_count,
                    segment_count=sum(1 for s in result.segments if s.parent_id is None),
                    embedding_tokens=result.embedding_tokens,
                    warnings=list(result.warnings),
                    indexed_version=result.version,
                )
            )
            # The segments have new ids even when the version is the same, so the graph must be built from them.
            session.execute(
                update(DocumentGraph)
                .where(
                    DocumentGraph.workspace_id == job.workspace_id,
                    DocumentGraph.knowledge_base_id == job.knowledge_base_id,
                    DocumentGraph.document_id == job.document_id,
                )
                .values(indexed_version="")
            )
            return True


def _write_index(session: Session, job: IndexJob, result: IndexedDocument) -> None:
    kb_id = job.knowledge_base_id
    pgvector_index.ensure_table(session, kb_id)
    if result.vectors:
        dimension = len(next(iter(result.vectors.values())))
        pgvector_index.ensure_embedding_column(session, kb_id, dimension)
        session.execute(
            update(KnowledgeBase)
            .where(KnowledgeBase.workspace_id == job.workspace_id, KnowledgeBase.id == kb_id)
            .values(embedding_dimension=dimension)
        )
    session.execute(
        delete(Segment).where(
            Segment.workspace_id == job.workspace_id,
            Segment.knowledge_base_id == kb_id,
            Segment.document_id == job.document_id,
        )
    )
    if result.segments:
        session.execute(
            insert(Segment),
            [
                {
                    "id": s.id,
                    "workspace_id": job.workspace_id,
                    "knowledge_base_id": kb_id,
                    "document_id": job.document_id,
                    "parent_id": s.parent_id,
                    "position": s.position,
                    "content": s.content,
                    "content_hash": hashlib.sha256(s.content.encode("utf-8")).hexdigest(),
                    "char_count": len(s.content),
                    "page": s.page,
                    "enabled": True,
                    "heading": s.heading,
                }
                for s in result.segments
            ],
        )
    rows = [
        pgvector_index.IndexRow(
            segment_id=s.id,
            workspace_id=job.workspace_id,
            document_id=job.document_id,
            tokens=result.tokens.get(s.id, []),
            embedding=result.vectors.get(s.id),
        )
        for s in result.segments
        if s.searchable
    ]
    pgvector_index.insert_rows(session, kb_id, rows)


def _job(
    session: Session, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId, *, lock: bool
) -> IndexJob | None:
    statement = (
        select(Document, UploadedFile, KnowledgeBase)
        .join(UploadedFile, UploadedFile.id == Document.file_id)
        .join(KnowledgeBase, KnowledgeBase.id == Document.knowledge_base_id)
        .where(
            Document.workspace_id == workspace_id,
            Document.knowledge_base_id == kb_id,
            Document.id == doc_id,
            KnowledgeBase.workspace_id == workspace_id,
        )
    )
    row = session.execute(statement.with_for_update(of=Document) if lock else statement).first()
    if row is None:
        return None
    doc, file, kb = row
    settings = knowledge_base_settings(kb)
    return IndexJob(
        workspace_id=workspace_id,
        knowledge_base_id=kb_id,
        document_id=doc_id,
        file_key=FileKey(file.storage_key),
        extension=file.extension,
        content_hash=file.content_hash,
        status=DocumentStatus(doc.status),
        indexed_version=doc.indexed_version,
        chunking=settings.chunking,
        embedding=settings.embedding,
        reader=settings.reader,
        reader_fallback=settings.reader_fallback,
    )


def _scoped_update(workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> Update:
    return update(Document).where(
        Document.workspace_id == workspace_id, Document.knowledge_base_id == kb_id, Document.id == doc_id
    )
