"""SQL implementation of `KnowledgeStore`. Every statement filters by `workspace_id`."""

from collections.abc import Collection, Sequence
from itertools import starmap
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from adapters.vector_store import pgvector_index
from domain.knowledge.properties import PropertyField
from enums.knowledge import (
    ACTIVE_DOCUMENT_STATUSES,
    ChunkMode,
    DocumentStatus,
    ParentMode,
    ReaderKind,
)
from libs.caller import AccountId, WorkspaceId
from models import (
    App,
    AppKnowledgeBase,
    Document,
    ExternalKnowledgeApi,
    KnowledgeBase,
    Segment,
    UploadedFile,
)
from repositories.knowledge.property_json import fields_json, fields_of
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
    KnowledgeBaseSettings,
    NewDocument,
    ParentChildChunking,
    PendingFile,
    PendingFileNotFoundError,
    PropertyChange,
    PropertyFieldHasValuesError,
    PropertyFieldInUseError,
    PropertyFieldsChangedError,
    RemovedFiles,
    SegmentId,
    SegmentNotFoundError,
    SegmentPage,
    SegmentRecord,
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
        external=(
            ExternalSource(api_id=ExternalApiId(kb.external_api_id), knowledge_id=kb.external_knowledge_id or "")
            if kb.external_api_id
            else None
        ),
    )


# ---------- rows -> records ----------


def _kb_record(session: Session, kb: KnowledgeBase) -> KnowledgeBaseRecord:
    count = session.scalar(
        select(func.count())
        .select_from(Document)
        .where(Document.workspace_id == kb.workspace_id, Document.knowledge_base_id == kb.id)
    )
    return KnowledgeBaseRecord(
        id=KnowledgeBaseId(kb.id),
        settings=_settings(kb),
        embedding_dimension=kb.embedding_dimension,
        document_count=count or 0,
        created_at=kb.created_at,
        property_fields=fields_of(kb.property_fields),
    )


def _document_record(doc: Document, file: UploadedFile) -> DocumentRecord:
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
        created_at=doc.created_at,
        warnings=tuple(doc.warnings or ()),
        properties=dict(doc.properties),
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
        heading=segment.heading,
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
                current_settings = _settings(kb)
                embedding_changed = current_settings.embedding != settings.embedding
                reindex_needed = (
                    embedding_changed
                    or current_settings.chunking != settings.chunking
                    or current_settings.reader != settings.reader
                    or current_settings.reader_fallback != settings.reader_fallback
                )
                for column, value in _columns(settings).items():
                    setattr(kb, column, value)
                if embedding_changed:
                    kb.embedding_dimension = None
                if reindex_needed:
                    session.execute(
                        update(Document)
                        .where(
                            Document.workspace_id == workspace_id,
                            Document.knowledge_base_id == kb_id,
                            Document.status.notin_((DocumentStatus.PENDING, DocumentStatus.CANCELLED)),
                        )
                        .values(status=DocumentStatus.QUEUED, error=None)
                    )
                session.flush()
                return _kb_record(session, kb)
        except IntegrityError as error:
            raise KnowledgeBaseNameTakenError from error

    def set_property_fields(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, fields: Sequence[PropertyField]
    ) -> KnowledgeBaseRecord:
        with self._sessions.begin() as session:
            kb = _load_kb(session, workspace_id, kb_id, lock=True)
            kept = {f.name: f.type for f in fields}
            changed = [f.name for f in fields_of(kb.property_fields) if kept.get(f.name) is not f.type]
            _check_unused(session, workspace_id, kb_id, changed)
            _drop_values(session, workspace_id, kb_id, changed, retyped=kept.keys())
            kb.property_fields = fields_json(fields)
            session.flush()
            return _kb_record(session, kb)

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
                status=document.status,
                content_hash=stored.content_hash,
                created_by=document.created_by,
            )
            session.add(doc)
            session.flush()
            return _document_record(doc, file)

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
            return list(starmap(_document_record, created))

    def list_documents(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> list[DocumentRecord]:
        with self._sessions() as session:
            _load_kb(session, workspace_id, kb_id)
            rows = session.execute(
                select(Document, UploadedFile)
                .join(UploadedFile, UploadedFile.id == Document.file_id)
                .where(Document.workspace_id == workspace_id, Document.knowledge_base_id == kb_id)
                .order_by(Document.position)
            )
            return list(starmap(_document_record, rows))

    def get_document(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> DocumentRecord:
        with self._sessions() as session:
            return _document_record(*_load_document(session, workspace_id, kb_id, doc_id))

    def set_document_enabled(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId, enabled: bool
    ) -> DocumentRecord:
        with self._sessions.begin() as session:
            doc, file = _load_document(session, workspace_id, kb_id, doc_id)
            doc.enabled = enabled
            session.flush()
            return _document_record(doc, file)

    def requeue_document(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> DocumentRecord:
        with self._sessions.begin() as session:
            doc, file = _load_document(session, workspace_id, kb_id, doc_id)
            doc.status = DocumentStatus.QUEUED
            doc.error = None
            doc.indexed_version = None
            session.flush()
            return _document_record(doc, file)

    def cancel_document(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> DocumentRecord:
        with self._sessions.begin() as session:
            doc, file = _load_document(session, workspace_id, kb_id, doc_id)
            if DocumentStatus(doc.status) in ACTIVE_DOCUMENT_STATUSES:
                doc.status = DocumentStatus.CANCELLED
                doc.error = None
                session.flush()
            return _document_record(doc, file)

    def change_document_properties(self, change: PropertyChange) -> list[DocumentRecord]:
        workspace_id, kb_id = change.workspace_id, change.knowledge_base_id
        with self._sessions.begin() as session:
            # The lock keeps the fields, against which the values were checked, as they are until the commit.
            kb = _load_kb(session, workspace_id, kb_id, lock=True)
            if fields_of(kb.property_fields) != change.fields:
                raise PropertyFieldsChangedError
            rows = session.execute(
                select(Document, UploadedFile)
                .join(UploadedFile, UploadedFile.id == Document.file_id)
                .where(
                    Document.workspace_id == workspace_id,
                    Document.knowledge_base_id == kb_id,
                    Document.id.in_(change.document_ids),
                )
            ).all()
            found = {doc.id: (doc, file) for doc, file in rows}
            if len(found) != len(change.document_ids):
                raise DocumentNotFoundError
            for doc, _ in found.values():
                merged = {**doc.properties, **change.values}
                doc.properties = {name: value for name, value in merged.items() if value is not None}
            session.flush()
            return [_document_record(*found[doc_id]) for doc_id in change.document_ids]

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


def _check_unused(session: Session, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, names: Sequence[str]) -> None:
    """Raises `PropertyFieldInUseError` for the first of `names` that an app's conditions use."""
    if not names:
        return
    links = session.execute(
        select(App.name, AppKnowledgeBase.filters)
        .join(App, App.id == AppKnowledgeBase.app_id)
        .where(AppKnowledgeBase.workspace_id == workspace_id, AppKnowledgeBase.knowledge_base_id == kb_id)
        .order_by(App.name)
    ).all()
    for name in names:
        used_by = tuple(app for app, filters in links if any(c["field"] == name for c in filters))
        if used_by:
            raise PropertyFieldInUseError(name, used_by)


def _drop_values(
    session: Session,
    workspace_id: WorkspaceId,
    kb_id: KnowledgeBaseId,
    names: Sequence[str],
    *,
    retyped: Collection[str],
) -> None:
    """Remove the values of `names` from every document; those also in `retyped` must have none."""
    if not names:
        return
    documents = session.scalars(
        select(Document).where(Document.workspace_id == workspace_id, Document.knowledge_base_id == kb_id)
    )
    for doc in documents:
        held = doc.properties.keys() & set(names)
        if held & set(retyped):
            raise PropertyFieldHasValuesError
        if held:
            doc.properties = {name: value for name, value in doc.properties.items() if name not in held}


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
