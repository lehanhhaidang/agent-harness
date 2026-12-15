"""SQL implementation of `KnowledgeStore`. Every statement filters by `workspace_id`.

Access changes lock the knowledge base row (`SELECT ... FOR UPDATE`), so a document's roles
are checked against the knowledge base's roles as they are at commit, and two admins editing
access at once are serialized.
"""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from adapters.vector_store import pgvector_index
from enums.knowledge import ChunkMode, DocumentStatus, ParentMode, ReaderKind, RetrievalMethod
from libs.caller import AccountId, AppId, WorkspaceId
from models import (
    App,
    AppRole,
    Document,
    DocumentRole,
    ExternalKnowledgeApi,
    KnowledgeBase,
    KnowledgeBaseRole,
    Segment,
    UploadedFile,
)
from services.apps.contracts import RoleId
from services.external_knowledge.contracts import ExternalApiId, ExternalApiNotFoundError
from services.files.contracts import FileKey, StoredFile
from services.knowledge.contracts import (
    ChunkSettings,
    DocumentId,
    DocumentNotFoundError,
    DocumentRecord,
    EmbeddingChoice,
    ExternalSource,
    FileId,
    GeneralChunking,
    KnowledgeBaseId,
    KnowledgeBaseNameTakenError,
    KnowledgeBaseNotFoundError,
    KnowledgeBaseRecord,
    KnowledgeBaseRolesInUseError,
    KnowledgeBaseSettings,
    NewDocument,
    ParentChildChunking,
    PendingFile,
    PendingFileNotFoundError,
    RemovedFiles,
    RetrievalSettings,
    RoleOption,
    RolesOutsideKnowledgeBaseError,
    SegmentId,
    SegmentNotFoundError,
    SegmentPage,
    SegmentRecord,
    UnknownRolesError,
)

# ---------- settings <-> JSON ----------


def _chunking_json(chunking: ChunkSettings) -> dict[str, Any]:
    if isinstance(chunking, GeneralChunking):
        return {"max_chars": chunking.max_chars, "overlap_chars": chunking.overlap_chars}
    return {
        "parent_mode": chunking.parent_mode.value,
        "parent_max_chars": chunking.parent_max_chars,
        "child_max_chars": chunking.child_max_chars,
    }


def _chunking(mode: ChunkMode, data: dict[str, Any]) -> ChunkSettings:
    if mode is ChunkMode.GENERAL:
        return GeneralChunking(
            max_chars=int(data.get("max_chars", 500)), overlap_chars=int(data.get("overlap_chars", 50))
        )
    return ParentChildChunking(
        parent_mode=ParentMode(data.get("parent_mode", ParentMode.PARAGRAPH)),
        parent_max_chars=int(data.get("parent_max_chars", 1024)),
        child_max_chars=int(data.get("child_max_chars", 512)),
    )


def _retrieval_json(retrieval: RetrievalSettings) -> dict[str, Any]:
    return {
        "method": retrieval.method.value,
        "vector_weight": retrieval.vector_weight,
        "top_k": retrieval.top_k,
        "score_threshold": retrieval.score_threshold,
        "rerank_enabled": retrieval.rerank_enabled,
    }


def _retrieval(data: dict[str, Any]) -> RetrievalSettings:
    defaults = RetrievalSettings()
    return RetrievalSettings(
        method=RetrievalMethod(data.get("method", defaults.method)),
        vector_weight=float(data.get("vector_weight", defaults.vector_weight)),
        top_k=int(data.get("top_k", defaults.top_k)),
        score_threshold=data.get("score_threshold"),
        rerank_enabled=bool(data.get("rerank_enabled", False)),
    )


def _columns(settings: KnowledgeBaseSettings) -> dict[str, Any]:
    return {
        "name": settings.name,
        "description": settings.description,
        "chunk_mode": settings.chunking.mode,
        "chunk_settings": _chunking_json(settings.chunking),
        "embedding_provider": settings.embedding.provider,
        "embedding_model": settings.embedding.model,
        "reader": settings.reader,
        "reader_fallback": settings.reader_fallback,
        "retrieval_settings": _retrieval_json(settings.retrieval),
        "external_api_id": settings.external.api_id if settings.external else None,
        "external_knowledge_id": settings.external.knowledge_id if settings.external else None,
    }


def knowledge_base_settings(kb: KnowledgeBase) -> KnowledgeBaseSettings:
    """Settings of a loaded knowledge base row. Shared with the indexing repository."""
    return _settings(kb)


def _settings(kb: KnowledgeBase) -> KnowledgeBaseSettings:
    return KnowledgeBaseSettings(
        name=kb.name,
        description=kb.description,
        chunking=_chunking(kb.chunk_mode, kb.chunk_settings),
        embedding=EmbeddingChoice(provider=kb.embedding_provider, model=kb.embedding_model),
        reader=ReaderKind(kb.reader),
        reader_fallback=kb.reader_fallback,
        retrieval=_retrieval(kb.retrieval_settings),
        external=(
            ExternalSource(api_id=ExternalApiId(kb.external_api_id), knowledge_id=kb.external_knowledge_id or "")
            if kb.external_api_id
            else None
        ),
    )


# ---------- rows -> records ----------


def _kb_record(session: Session, kb: KnowledgeBase) -> KnowledgeBaseRecord:
    role_ids = session.scalars(
        select(KnowledgeBaseRole.role_id)
        .where(KnowledgeBaseRole.workspace_id == kb.workspace_id, KnowledgeBaseRole.knowledge_base_id == kb.id)
        .order_by(KnowledgeBaseRole.created_at, KnowledgeBaseRole.role_id)
    )
    count = session.scalar(
        select(func.count())
        .select_from(Document)
        .where(Document.workspace_id == kb.workspace_id, Document.knowledge_base_id == kb.id)
    )
    return KnowledgeBaseRecord(
        id=KnowledgeBaseId(kb.id),
        settings=_settings(kb),
        embedding_dimension=kb.embedding_dimension,
        role_ids=tuple(RoleId(r) for r in role_ids),
        document_count=count or 0,
        created_at=kb.created_at,
    )


def _document_record(session: Session, doc: Document, file: UploadedFile) -> DocumentRecord:
    role_ids = session.scalars(
        select(DocumentRole.role_id)
        .where(DocumentRole.workspace_id == doc.workspace_id, DocumentRole.document_id == doc.id)
        .order_by(DocumentRole.created_at, DocumentRole.role_id)
    )
    return DocumentRecord(
        id=DocumentId(doc.id),
        knowledge_base_id=KnowledgeBaseId(doc.knowledge_base_id),
        name=doc.name,
        extension=file.extension,
        size_bytes=file.size_bytes,
        status=DocumentStatus(doc.status),
        error=doc.error,
        enabled=doc.enabled,
        char_count=doc.char_count,
        segment_count=doc.segment_count,
        role_ids=tuple(RoleId(r) for r in role_ids),
        created_at=doc.created_at,
        warnings=tuple(doc.warnings or ()),
    )


def _segment_record(segment: Segment) -> SegmentRecord:
    return SegmentRecord(
        id=SegmentId(segment.id),
        document_id=DocumentId(segment.document_id),
        parent_id=SegmentId(segment.parent_id) if segment.parent_id else None,
        position=segment.position,
        content=segment.content,
        char_count=segment.char_count,
        enabled=segment.enabled,
    )


class SqlKnowledgeStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    # ---------- knowledge bases ----------

    def create_knowledge_base(self, workspace_id: WorkspaceId, settings: KnowledgeBaseSettings) -> KnowledgeBaseRecord:
        try:
            with self._sessions.begin() as session:
                _check_external(session, workspace_id, settings)
                kb = KnowledgeBase(workspace_id=workspace_id, **_columns(settings))
                session.add(kb)
                session.flush()
                return _kb_record(session, kb)
        except IntegrityError as error:
            raise KnowledgeBaseNameTakenError from error

    def list_knowledge_bases(self, workspace_id: WorkspaceId) -> list[KnowledgeBaseRecord]:
        with self._sessions() as session:
            rows = session.scalars(
                select(KnowledgeBase)
                .where(KnowledgeBase.workspace_id == workspace_id, KnowledgeBase.managed.is_(None))
                .order_by(KnowledgeBase.name)
            )
            return [_kb_record(session, kb) for kb in rows]

    def get_knowledge_base(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> KnowledgeBaseRecord:
        with self._sessions() as session:
            return _kb_record(session, _load_kb(session, workspace_id, kb_id))

    def update_knowledge_base(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, settings: KnowledgeBaseSettings
    ) -> KnowledgeBaseRecord:
        try:
            with self._sessions.begin() as session:
                kb = _load_kb(session, workspace_id, kb_id, lock=True)
                _check_external(session, workspace_id, settings)
                embedding_changed = (kb.embedding_provider, kb.embedding_model) != (
                    settings.embedding.provider,
                    settings.embedding.model,
                )
                for column, value in _columns(settings).items():
                    setattr(kb, column, value)
                if embedding_changed:
                    kb.embedding_dimension = None
                    session.execute(
                        update(Document)
                        .where(Document.workspace_id == workspace_id, Document.knowledge_base_id == kb_id)
                        .values(status=DocumentStatus.QUEUED, error=None)
                    )
                session.flush()
                return _kb_record(session, kb)
        except IntegrityError as error:
            raise KnowledgeBaseNameTakenError from error

    def delete_knowledge_base(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> RemovedFiles:
        with self._sessions.begin() as session:
            _load_kb(session, workspace_id, kb_id, lock=True)
            file_ids = list(
                session.scalars(
                    select(Document.file_id).where(
                        Document.workspace_id == workspace_id, Document.knowledge_base_id == kb_id
                    )
                )
            )
            pgvector_index.drop_table(session, kb_id)
            session.execute(
                delete(KnowledgeBase).where(KnowledgeBase.workspace_id == workspace_id, KnowledgeBase.id == kb_id)
            )
            return RemovedFiles(keys=_delete_files(session, workspace_id, file_ids))

    def set_knowledge_base_roles(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, role_ids: Sequence[RoleId]
    ) -> KnowledgeBaseRecord:
        with self._sessions.begin() as session:
            kb = _load_kb(session, workspace_id, kb_id, lock=True)
            _check_roles_exist(session, workspace_id, role_ids)
            blocking = session.scalars(
                select(Document.name)
                .join(DocumentRole, DocumentRole.document_id == Document.id)
                .where(
                    DocumentRole.workspace_id == workspace_id,
                    DocumentRole.knowledge_base_id == kb_id,
                    DocumentRole.role_id.not_in(role_ids),
                )
                .distinct()
                .order_by(Document.name)
            ).all()
            if blocking:
                raise KnowledgeBaseRolesInUseError(list(blocking))
            session.execute(
                delete(KnowledgeBaseRole).where(
                    KnowledgeBaseRole.workspace_id == workspace_id, KnowledgeBaseRole.knowledge_base_id == kb_id
                )
            )
            session.add_all(
                KnowledgeBaseRole(workspace_id=workspace_id, knowledge_base_id=kb_id, role_id=r) for r in role_ids
            )
            session.flush()
            return _kb_record(session, kb)

    def grant_knowledge_base_roles(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, role_ids: Sequence[RoleId]
    ) -> KnowledgeBaseRecord:
        with self._sessions.begin() as session:
            kb = _load_kb(session, workspace_id, kb_id, lock=True)
            _check_roles_exist(session, workspace_id, role_ids)
            granted = set(
                session.scalars(
                    select(KnowledgeBaseRole.role_id).where(
                        KnowledgeBaseRole.workspace_id == workspace_id, KnowledgeBaseRole.knowledge_base_id == kb_id
                    )
                )
            )
            session.add_all(
                KnowledgeBaseRole(workspace_id=workspace_id, knowledge_base_id=kb_id, role_id=r)
                for r in role_ids
                if r not in granted
            )
            session.flush()
            return _kb_record(session, kb)

    def list_role_options(self, workspace_id: WorkspaceId) -> list[RoleOption]:
        with self._sessions() as session:
            rows = session.execute(
                select(AppRole.id, AppRole.app_id, App.name, AppRole.name)
                .join(App, App.id == AppRole.app_id)
                .where(AppRole.workspace_id == workspace_id, App.workspace_id == workspace_id, App.managed.is_(None))
                .order_by(App.name, AppRole.name)
            )
            return [
                RoleOption(id=RoleId(role_id), app_id=AppId(app_id), app_name=app_name, name=name)
                for role_id, app_id, app_name, name in rows
            ]

    # ---------- documents ----------

    def add_document(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, document: NewDocument) -> DocumentRecord:
        with self._sessions.begin() as session:
            _load_kb(session, workspace_id, kb_id, lock=True)
            stored = document.file
            file = UploadedFile(
                workspace_id=workspace_id,
                storage_key=stored.key,
                name=stored.filename[:255],
                extension=stored.extension,
                size_bytes=stored.size_bytes,
                content_hash=stored.content_hash,
                created_by=document.created_by,
            )
            session.add(file)
            session.flush()
            last = session.scalar(
                select(func.max(Document.position)).where(
                    Document.workspace_id == workspace_id, Document.knowledge_base_id == kb_id
                )
            )
            doc = Document(
                workspace_id=workspace_id,
                knowledge_base_id=kb_id,
                file_id=file.id,
                name=document.name,
                position=(last or 0) + 1,
                content_hash=stored.content_hash,
                created_by=document.created_by,
            )
            session.add(doc)
            session.flush()
            return _document_record(session, doc, file)

    def add_pending_file(self, workspace_id: WorkspaceId, file: StoredFile, created_by: AccountId) -> PendingFile:
        with self._sessions.begin() as session:
            row = _file_row(workspace_id, file, created_by)
            session.add(row)
            session.flush()
            return _pending(row)

    def get_pending_file(self, workspace_id: WorkspaceId, file_id: FileId) -> PendingFile:
        with self._sessions() as session:
            return _pending(_load_pending(session, workspace_id, file_id))

    def delete_pending_file(self, workspace_id: WorkspaceId, file_id: FileId) -> RemovedFiles:
        with self._sessions.begin() as session:
            row = _load_pending(session, workspace_id, file_id, lock=True)
            key = FileKey(row.storage_key)
            session.delete(row)
            return RemovedFiles(keys=(key,))

    def add_documents_from_files(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, file_ids: Sequence[FileId], created_by: AccountId
    ) -> list[DocumentRecord]:
        with self._sessions.begin() as session:
            _load_kb(session, workspace_id, kb_id, lock=True)
            files = [_load_pending(session, workspace_id, file_id, lock=True) for file_id in file_ids]
            last = session.scalar(
                select(func.max(Document.position)).where(
                    Document.workspace_id == workspace_id, Document.knowledge_base_id == kb_id
                )
            )
            created = []
            for offset, file in enumerate(files, start=1):
                doc = Document(
                    workspace_id=workspace_id,
                    knowledge_base_id=kb_id,
                    file_id=file.id,
                    name=file.name,
                    position=(last or 0) + offset,
                    content_hash=file.content_hash,
                    created_by=created_by,
                )
                session.add(doc)
                created.append((doc, file))
            session.flush()
            return [_document_record(session, doc, file) for doc, file in created]

    def list_documents(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> list[DocumentRecord]:
        with self._sessions() as session:
            _load_kb(session, workspace_id, kb_id)
            rows = session.execute(
                select(Document, UploadedFile)
                .join(UploadedFile, UploadedFile.id == Document.file_id)
                .where(Document.workspace_id == workspace_id, Document.knowledge_base_id == kb_id)
                .order_by(Document.position)
            )
            return [_document_record(session, doc, file) for doc, file in rows]

    def get_document(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> DocumentRecord:
        with self._sessions() as session:
            return _document_record(session, *_load_document(session, workspace_id, kb_id, doc_id))

    def set_document_enabled(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId, enabled: bool
    ) -> DocumentRecord:
        with self._sessions.begin() as session:
            doc, file = _load_document(session, workspace_id, kb_id, doc_id)
            doc.enabled = enabled
            session.flush()
            return _document_record(session, doc, file)

    def set_document_roles(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId, role_ids: Sequence[RoleId]
    ) -> DocumentRecord:
        with self._sessions.begin() as session:
            _load_kb(session, workspace_id, kb_id, lock=True)
            doc, file = _load_document(session, workspace_id, kb_id, doc_id)
            _check_roles_exist(session, workspace_id, role_ids)
            kb_roles = set(
                session.scalars(
                    select(KnowledgeBaseRole.role_id).where(
                        KnowledgeBaseRole.workspace_id == workspace_id, KnowledgeBaseRole.knowledge_base_id == kb_id
                    )
                )
            )
            if not set(role_ids) <= kb_roles:
                raise RolesOutsideKnowledgeBaseError
            session.execute(
                delete(DocumentRole).where(
                    DocumentRole.workspace_id == workspace_id, DocumentRole.document_id == doc_id
                )
            )
            session.add_all(
                DocumentRole(workspace_id=workspace_id, knowledge_base_id=kb_id, document_id=doc_id, role_id=r)
                for r in role_ids
            )
            session.flush()
            return _document_record(session, doc, file)

    def requeue_document(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> DocumentRecord:
        with self._sessions.begin() as session:
            doc, file = _load_document(session, workspace_id, kb_id, doc_id)
            doc.status = DocumentStatus.QUEUED
            doc.error = None
            doc.indexed_version = None
            session.flush()
            return _document_record(session, doc, file)

    def delete_document(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> RemovedFiles:
        with self._sessions.begin() as session:
            doc, file = _load_document(session, workspace_id, kb_id, doc_id)
            session.delete(doc)
            session.flush()
            return RemovedFiles(keys=_delete_files(session, workspace_id, [file.id]))

    # ---------- segments ----------

    def list_segments(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId, offset: int, limit: int
    ) -> SegmentPage:
        with self._sessions() as session:
            _load_document(session, workspace_id, kb_id, doc_id)
            scope = (
                Segment.workspace_id == workspace_id,
                Segment.knowledge_base_id == kb_id,
                Segment.document_id == doc_id,
            )
            total = session.scalar(select(func.count()).select_from(Segment).where(*scope)) or 0
            rows = session.scalars(
                select(Segment).where(*scope).order_by(Segment.position, Segment.id).offset(offset).limit(limit)
            )
            return SegmentPage(items=[_segment_record(s) for s in rows], total=total)

    def set_segment_enabled(
        self,
        workspace_id: WorkspaceId,
        kb_id: KnowledgeBaseId,
        doc_id: DocumentId,
        segment_id: SegmentId,
        enabled: bool,
    ) -> SegmentRecord:
        with self._sessions.begin() as session:
            segment = session.scalar(
                select(Segment).where(
                    Segment.workspace_id == workspace_id,
                    Segment.knowledge_base_id == kb_id,
                    Segment.document_id == doc_id,
                    Segment.id == segment_id,
                )
            )
            if segment is None:
                raise SegmentNotFoundError
            segment.enabled = enabled
            session.flush()
            return _segment_record(segment)


# ---------- helpers ----------


def _check_external(session: Session, workspace_id: WorkspaceId, settings: KnowledgeBaseSettings) -> None:
    """An external base may only use a connection of its own workspace."""
    if settings.external is None:
        return
    found = session.scalar(
        select(ExternalKnowledgeApi.id).where(
            ExternalKnowledgeApi.workspace_id == workspace_id, ExternalKnowledgeApi.id == settings.external.api_id
        )
    )
    if found is None:
        raise ExternalApiNotFoundError


def _file_row(workspace_id: WorkspaceId, file: StoredFile, created_by: AccountId | None) -> UploadedFile:
    return UploadedFile(
        workspace_id=workspace_id,
        storage_key=file.key,
        name=file.filename[:255],
        extension=file.extension,
        size_bytes=file.size_bytes,
        content_hash=file.content_hash,
        created_by=created_by,
    )


def _load_pending(session: Session, workspace_id: WorkspaceId, file_id: FileId, *, lock: bool = False) -> UploadedFile:
    """A file of the workspace that no document uses. Locked rows keep two requests from claiming it."""
    statement = select(UploadedFile).where(
        UploadedFile.workspace_id == workspace_id,
        UploadedFile.id == file_id,
        ~select(Document.id).where(Document.file_id == UploadedFile.id).exists(),
    )
    row = session.scalar(statement.with_for_update() if lock else statement)
    if row is None:
        raise PendingFileNotFoundError
    return row


def _pending(row: UploadedFile) -> PendingFile:
    return PendingFile(
        id=FileId(row.id),
        name=row.name,
        extension=row.extension,
        size_bytes=row.size_bytes,
        key=FileKey(row.storage_key),
        created_at=row.created_at,
    )


def _load_kb(
    session: Session, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, *, lock: bool = False
) -> KnowledgeBase:
    statement = select(KnowledgeBase).where(KnowledgeBase.workspace_id == workspace_id, KnowledgeBase.id == kb_id)
    kb = session.scalar(statement.with_for_update() if lock else statement)
    if kb is None:
        raise KnowledgeBaseNotFoundError
    return kb


def _load_document(
    session: Session, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId
) -> tuple[Document, UploadedFile]:
    row = session.execute(
        select(Document, UploadedFile)
        .join(UploadedFile, UploadedFile.id == Document.file_id)
        .where(Document.workspace_id == workspace_id, Document.knowledge_base_id == kb_id, Document.id == doc_id)
    ).first()
    if row is None:
        raise DocumentNotFoundError
    doc, file = row
    return doc, file


def _check_roles_exist(session: Session, workspace_id: WorkspaceId, role_ids: Sequence[RoleId]) -> None:
    if not role_ids:
        return
    found = set(
        session.scalars(select(AppRole.id).where(AppRole.workspace_id == workspace_id, AppRole.id.in_(role_ids)))
    )
    if found != set(role_ids):
        raise UnknownRolesError


def _delete_files(session: Session, workspace_id: WorkspaceId, file_ids: Sequence[Any]) -> tuple[FileKey, ...]:
    """Delete file rows no document references any more, and return their storage keys."""
    if not file_ids:
        return ()
    keys = tuple(
        FileKey(k)
        for k in session.scalars(
            select(UploadedFile.storage_key).where(
                UploadedFile.workspace_id == workspace_id, UploadedFile.id.in_(file_ids)
            )
        )
    )
    session.execute(
        delete(UploadedFile).where(UploadedFile.workspace_id == workspace_id, UploadedFile.id.in_(file_ids))
    )
    return keys
