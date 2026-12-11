"""Knowledge bases, their documents and segments, read access by role, and workspace upload limits."""

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Path, Query, UploadFile, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from enums.knowledge import ChunkMode, DocumentStatus, ParentMode, ReaderKind, RetrievalMethod, SearchMode
from extensions.dependencies import ServicesDep
from services.apps.contracts import RoleId
from services.external_knowledge.contracts import ExternalApiId
from services.files.contracts import SUPPORTED_EXTENSIONS, FileTooLargeError, Upload, UploadLimits
from services.knowledge.contracts import (
    ChunkSettings,
    DocumentId,
    DocumentRecord,
    EmbeddingChoice,
    ExternalSource,
    GeneralChunking,
    KnowledgeBaseId,
    KnowledgeBaseRecord,
    KnowledgeBaseSettings,
    ParentChildChunking,
    RetrievalSettings,
    SegmentId,
    SegmentRecord,
)

router = APIRouter(prefix="/console/api", tags=["knowledge"])

BYTES_PER_MB = 1024 * 1024

# ---------- bodies ----------


class GeneralChunkingBody(BaseModel):
    mode: Literal[ChunkMode.GENERAL] = ChunkMode.GENERAL
    max_chars: int = 500
    overlap_chars: int = 50


class ParentChildChunkingBody(BaseModel):
    mode: Literal[ChunkMode.PARENT_CHILD] = ChunkMode.PARENT_CHILD
    parent_mode: ParentMode = ParentMode.PARAGRAPH
    parent_max_chars: int = 1024
    child_max_chars: int = 512


ChunkingBody = Annotated[GeneralChunkingBody | ParentChildChunkingBody, Field(discriminator="mode")]


class EmbeddingBody(BaseModel):
    provider: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=200)


class RetrievalBody(BaseModel):
    method: RetrievalMethod = RetrievalMethod.HYBRID
    vector_weight: float = 0.7
    top_k: int = 4
    score_threshold: float | None = None
    rerank_enabled: bool = False


class ExternalSourceBody(BaseModel):
    api_id: UUID
    knowledge_id: str = Field(min_length=1, max_length=512)
    """The external service's own id for this knowledge."""


class KnowledgeBaseBody(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=2000)
    chunking: ChunkingBody = Field(default_factory=GeneralChunkingBody)
    embedding: EmbeddingBody = Field(default_factory=EmbeddingBody)
    reader: ReaderKind = ReaderKind.BUILTIN
    reader_fallback: bool = False
    retrieval: RetrievalBody = Field(default_factory=RetrievalBody)
    external: ExternalSourceBody | None = None
    """Set to create an external knowledge base, searched by that connection. Fixed at creation."""


class RolesBody(BaseModel):
    role_ids: list[UUID] = Field(max_length=200)


class EnabledBody(BaseModel):
    enabled: bool


class UploadLimitsBody(BaseModel):
    max_file_mb: int = Field(ge=1)
    allowed_extensions: list[str] = Field(min_length=1, max_length=20)


@dataclass(frozen=True, slots=True)
class DocumentPath:
    """Path parameters naming one document of one knowledge base."""

    kb_id: Annotated[UUID, Path()]
    doc_id: Annotated[UUID, Path()]


@dataclass(frozen=True, slots=True)
class PageQuery:
    offset: Annotated[int, Query(ge=0)] = 0
    limit: Annotated[int, Query(ge=1, le=100)] = 20


# ---------- responses ----------


class KnowledgeBaseResponse(KnowledgeBaseBody):
    id: UUID
    search_mode: SearchMode
    """`external` for an external base; else `full_text` until an embedding model is chosen."""
    embedding_dimension: int | None
    role_ids: list[UUID]
    document_count: int
    created_at: datetime


class DocumentResponse(BaseModel):
    id: UUID
    knowledge_base_id: UUID
    name: str
    extension: str
    size_bytes: int
    status: DocumentStatus
    error: str | None
    enabled: bool
    char_count: int
    segment_count: int
    role_ids: list[UUID]
    """Empty: the document inherits the knowledge base's roles."""
    warnings: list[str]
    """From the last indexing, for example `legacy_vietnamese_font` or `no_embedding_model`."""
    created_at: datetime


class SegmentResponse(BaseModel):
    id: UUID
    document_id: UUID
    parent_id: UUID | None
    position: int
    content: str
    char_count: int
    enabled: bool


class SegmentPageResponse(BaseModel):
    items: list[SegmentResponse]
    total: int


class RoleOptionResponse(BaseModel):
    id: UUID
    app_id: UUID
    app_name: str
    name: str


class ReaderStatusResponse(BaseModel):
    kind: ReaderKind
    configured: bool
    reachable: bool


class UploadLimitsResponse(BaseModel):
    max_file_mb: int
    allowed_extensions: list[str]
    ceiling_mb: int
    """The operator's maximum; `max_file_mb` cannot exceed it."""
    supported_extensions: list[str]


# ---------- mapping ----------


def chunk_settings(chunking: GeneralChunkingBody | ParentChildChunkingBody) -> ChunkSettings:
    if isinstance(chunking, GeneralChunkingBody):
        return GeneralChunking(max_chars=chunking.max_chars, overlap_chars=chunking.overlap_chars)
    return ParentChildChunking(
        parent_mode=chunking.parent_mode,
        parent_max_chars=chunking.parent_max_chars,
        child_max_chars=chunking.child_max_chars,
    )


def _settings(body: KnowledgeBaseBody) -> KnowledgeBaseSettings:
    return KnowledgeBaseSettings(
        name=body.name,
        description=body.description,
        chunking=chunk_settings(body.chunking),
        embedding=EmbeddingChoice(provider=body.embedding.provider, model=body.embedding.model),
        reader=body.reader,
        reader_fallback=body.reader_fallback,
        retrieval=RetrievalSettings(**body.retrieval.model_dump()),
        external=(
            ExternalSource(api_id=ExternalApiId(body.external.api_id), knowledge_id=body.external.knowledge_id)
            if body.external
            else None
        ),
    )


def _chunking_body(record: KnowledgeBaseRecord) -> GeneralChunkingBody | ParentChildChunkingBody:
    chunking = record.settings.chunking
    if isinstance(chunking, GeneralChunking):
        return GeneralChunkingBody(max_chars=chunking.max_chars, overlap_chars=chunking.overlap_chars)
    return ParentChildChunkingBody(
        parent_mode=chunking.parent_mode,
        parent_max_chars=chunking.parent_max_chars,
        child_max_chars=chunking.child_max_chars,
    )


def _knowledge_base(record: KnowledgeBaseRecord) -> KnowledgeBaseResponse:
    settings = record.settings
    retrieval = settings.retrieval
    return KnowledgeBaseResponse(
        id=record.id,
        name=settings.name,
        description=settings.description,
        chunking=_chunking_body(record),
        embedding=EmbeddingBody(provider=settings.embedding.provider, model=settings.embedding.model),
        reader=settings.reader,
        reader_fallback=settings.reader_fallback,
        retrieval=RetrievalBody(
            method=retrieval.method,
            vector_weight=retrieval.vector_weight,
            top_k=retrieval.top_k,
            score_threshold=retrieval.score_threshold,
            rerank_enabled=retrieval.rerank_enabled,
        ),
        external=(
            ExternalSourceBody(api_id=settings.external.api_id, knowledge_id=settings.external.knowledge_id)
            if settings.external
            else None
        ),
        search_mode=record.search_mode,
        embedding_dimension=record.embedding_dimension,
        role_ids=list(record.role_ids),
        document_count=record.document_count,
        created_at=record.created_at,
    )


def document_response(record: DocumentRecord) -> DocumentResponse:
    return DocumentResponse(
        id=record.id,
        knowledge_base_id=record.knowledge_base_id,
        name=record.name,
        extension=record.extension,
        size_bytes=record.size_bytes,
        status=record.status,
        error=record.error,
        enabled=record.enabled,
        char_count=record.char_count,
        segment_count=record.segment_count,
        role_ids=list(record.role_ids),
        warnings=list(record.warnings),
        created_at=record.created_at,
    )


def _segment(record: SegmentRecord) -> SegmentResponse:
    return SegmentResponse(
        id=record.id,
        document_id=record.document_id,
        parent_id=record.parent_id,
        position=record.position,
        content=record.content,
        char_count=record.char_count,
        enabled=record.enabled,
    )


def _limits(limits: UploadLimits, ceiling_bytes: int, supported: frozenset[str]) -> UploadLimitsResponse:
    return UploadLimitsResponse(
        max_file_mb=max(1, limits.max_file_bytes // BYTES_PER_MB),
        allowed_extensions=sorted(limits.allowed_extensions),
        ceiling_mb=ceiling_bytes // BYTES_PER_MB,
        supported_extensions=sorted(supported),
    )


def _roles(body: RolesBody) -> list[RoleId]:
    return [RoleId(r) for r in body.role_ids]


# ---------- knowledge bases ----------


@router.get("/knowledge-bases", response_model=list[KnowledgeBaseResponse])
def list_knowledge_bases(caller: AdminDep, services: ServicesDep) -> list[KnowledgeBaseResponse]:
    return [_knowledge_base(kb) for kb in services.knowledge.list_knowledge_bases(caller)]


@router.post("/knowledge-bases", response_model=KnowledgeBaseResponse, status_code=status.HTTP_201_CREATED)
def create_knowledge_base(body: KnowledgeBaseBody, caller: AdminDep, services: ServicesDep) -> KnowledgeBaseResponse:
    """New knowledge bases grant no roles; nobody can read them until roles are set."""
    return _knowledge_base(services.knowledge.create(caller, _settings(body)))


@router.get("/knowledge-bases/role-options", response_model=list[RoleOptionResponse])
def list_knowledge_role_options(caller: AdminDep, services: ServicesDep) -> list[RoleOptionResponse]:
    """Every app role in the workspace, to choose who may read a knowledge base."""
    return [
        RoleOptionResponse(id=o.id, app_id=o.app_id, app_name=o.app_name, name=o.name)
        for o in services.knowledge.role_options(caller)
    ]


@router.get("/readers", response_model=list[ReaderStatusResponse])
def list_reader_statuses(caller: AdminDep, services: ServicesDep) -> list[ReaderStatusResponse]:
    """Readers this install offers (built-in always; Docling and Unstructured when installed), and if they answer."""
    return [
        ReaderStatusResponse(kind=s.kind, configured=s.configured, reachable=s.reachable)
        for s in services.knowledge.reader_statuses(caller)
    ]


@router.get("/knowledge-bases/{kb_id}", response_model=KnowledgeBaseResponse)
def get_knowledge_base(kb_id: UUID, caller: AdminDep, services: ServicesDep) -> KnowledgeBaseResponse:
    return _knowledge_base(services.knowledge.get(caller, KnowledgeBaseId(kb_id)))


@router.put("/knowledge-bases/{kb_id}", response_model=KnowledgeBaseResponse)
def update_knowledge_base(
    kb_id: UUID, body: KnowledgeBaseBody, caller: AdminDep, services: ServicesDep
) -> KnowledgeBaseResponse:
    """Changing the embedding provider or model puts every document back in the indexing queue."""
    return _knowledge_base(services.knowledge.update(caller, KnowledgeBaseId(kb_id), _settings(body)))


@router.delete("/knowledge-bases/{kb_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_knowledge_base(kb_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    services.knowledge.delete(caller, KnowledgeBaseId(kb_id))


@router.put("/knowledge-bases/{kb_id}/roles", response_model=KnowledgeBaseResponse)
def set_knowledge_base_roles(
    kb_id: UUID, body: RolesBody, caller: AdminDep, services: ServicesDep
) -> KnowledgeBaseResponse:
    """Replace the roles that may read the knowledge base. Refused while documents are limited to a removed role."""
    return _knowledge_base(services.knowledge.set_roles(caller, KnowledgeBaseId(kb_id), _roles(body)))


@router.post("/knowledge-bases/{kb_id}/roles/grant", response_model=KnowledgeBaseResponse)
def grant_knowledge_base_roles(
    kb_id: UUID, body: RolesBody, caller: AdminDep, services: ServicesDep
) -> KnowledgeBaseResponse:
    """Add roles that may read the knowledge base, keeping the roles it already has."""
    return _knowledge_base(services.knowledge.grant_roles(caller, KnowledgeBaseId(kb_id), _roles(body)))


# ---------- documents ----------


@router.get("/knowledge-bases/{kb_id}/documents", response_model=list[DocumentResponse])
def list_documents(kb_id: UUID, caller: AdminDep, services: ServicesDep) -> list[DocumentResponse]:
    return [document_response(d) for d in services.knowledge.list_documents(caller, KnowledgeBaseId(kb_id))]


@router.post("/knowledge-bases/{kb_id}/documents", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
def upload_document(
    kb_id: UUID, file: Annotated[UploadFile, File()], caller: AdminDep, services: ServicesDep
) -> DocumentResponse:
    """Upload one file. It is checked against the workspace's upload limits and queued for indexing."""
    limit = services.files.limits_for(caller).max_file_bytes
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise FileTooLargeError(limit)
    upload = Upload(filename=file.filename or "untitled", data=data)
    return document_response(services.knowledge.upload(caller, KnowledgeBaseId(kb_id), upload))


@router.get("/knowledge-bases/{kb_id}/documents/{doc_id}", response_model=DocumentResponse)
def get_document(kb_id: UUID, doc_id: UUID, caller: AdminDep, services: ServicesDep) -> DocumentResponse:
    return document_response(services.knowledge.get_document(caller, KnowledgeBaseId(kb_id), DocumentId(doc_id)))


@router.put("/knowledge-bases/{kb_id}/documents/{doc_id}/enabled", response_model=DocumentResponse)
def set_document_enabled(
    kb_id: UUID, doc_id: UUID, body: EnabledBody, caller: AdminDep, services: ServicesDep
) -> DocumentResponse:
    record = services.knowledge.set_document_enabled(caller, KnowledgeBaseId(kb_id), DocumentId(doc_id), body.enabled)
    return document_response(record)


@router.put("/knowledge-bases/{kb_id}/documents/{doc_id}/roles", response_model=DocumentResponse)
def set_document_roles(
    kb_id: UUID, doc_id: UUID, body: RolesBody, caller: AdminDep, services: ServicesDep
) -> DocumentResponse:
    """Limit the document to some of its knowledge base's roles. An empty list means it inherits them."""
    record = services.knowledge.set_document_roles(caller, KnowledgeBaseId(kb_id), DocumentId(doc_id), _roles(body))
    return document_response(record)


@router.post("/knowledge-bases/{kb_id}/documents/{doc_id}/reindex", response_model=DocumentResponse)
def reindex_document(kb_id: UUID, doc_id: UUID, caller: AdminDep, services: ServicesDep) -> DocumentResponse:
    """Queue the document for indexing again, for example after a failure or a stuck `queued` state."""
    return document_response(services.knowledge.reindex_document(caller, KnowledgeBaseId(kb_id), DocumentId(doc_id)))


@router.delete("/knowledge-bases/{kb_id}/documents/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(kb_id: UUID, doc_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    services.knowledge.delete_document(caller, KnowledgeBaseId(kb_id), DocumentId(doc_id))


# ---------- segments ----------


@router.get("/knowledge-bases/{kb_id}/documents/{doc_id}/segments", response_model=SegmentPageResponse)
def list_segments(
    doc: Annotated[DocumentPath, Depends()],
    page_query: Annotated[PageQuery, Depends()],
    caller: AdminDep,
    services: ServicesDep,
) -> SegmentPageResponse:
    page = services.knowledge.list_segments(
        caller, KnowledgeBaseId(doc.kb_id), DocumentId(doc.doc_id), page_query.offset, page_query.limit
    )
    return SegmentPageResponse(items=[_segment(s) for s in page.items], total=page.total)


@router.put("/knowledge-bases/{kb_id}/documents/{doc_id}/segments/{segment_id}/enabled", response_model=SegmentResponse)
def set_segment_enabled(
    doc: Annotated[DocumentPath, Depends()],
    segment_id: UUID,
    body: EnabledBody,
    caller: AdminDep,
    services: ServicesDep,
) -> SegmentResponse:
    record = services.knowledge.set_segment_enabled(
        caller, KnowledgeBaseId(doc.kb_id), DocumentId(doc.doc_id), SegmentId(segment_id), body.enabled
    )
    return _segment(record)


# ---------- upload limits ----------


@router.get("/workspace/upload-limits", response_model=UploadLimitsResponse)
def get_upload_limits(caller: AdminDep, services: ServicesDep) -> UploadLimitsResponse:
    files = services.files
    return _limits(files.limits_for(caller), files.ceiling_bytes, SUPPORTED_EXTENSIONS)


@router.put("/workspace/upload-limits", response_model=UploadLimitsResponse)
def set_upload_limits(body: UploadLimitsBody, caller: AdminDep, services: ServicesDep) -> UploadLimitsResponse:
    """The size cannot exceed the operator's ceiling; types must be ones the built-in reader supports."""
    files = services.files
    requested = UploadLimits(
        max_file_bytes=body.max_file_mb * BYTES_PER_MB, allowed_extensions=frozenset(body.allowed_extensions)
    )
    return _limits(files.set_limits(caller, requested), files.ceiling_bytes, SUPPORTED_EXTENSIONS)
