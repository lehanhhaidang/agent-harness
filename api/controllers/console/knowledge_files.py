"""The knowledge base wizard: upload files first, preview how they would be cut, then add them.

Sources: an established platform's dataset creation uploads files before the dataset exists,
previews the first segments with the chosen rules, and then creates documents from the files.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, UploadFile, status
from pydantic import BaseModel, Field

from controllers.body_limits import UPLOAD_BODY_BYTES
from controllers.console.admission import AdminDep
from controllers.console.knowledge import ChunkingBody, DocumentResponse, chunk_settings, document_response
from enums.knowledge import ReaderKind
from extensions.dependencies import ServicesDep
from services.files.contracts import FileTooLargeError, Upload
from services.knowledge.contracts import FileId, KnowledgeBaseId, PendingFile
from services.knowledge.preview import ChunkPreview

router = APIRouter(prefix="/console/api", tags=["knowledge"])

MAX_FILES_PER_REQUEST = 100


class PendingFileResponse(BaseModel):
    id: UUID
    name: str
    extension: str
    size_bytes: int
    created_at: datetime


class ChunkPreviewBody(BaseModel):
    chunking: ChunkingBody
    reader: ReaderKind = ReaderKind.BUILTIN


class PreviewChunkResponse(BaseModel):
    position: int
    content: str
    page: int | None
    children: list[str]
    heading: str
    """Path of the chunk's section, such as "Chapter 1 > Leave"; empty when it has none."""


class ChunkPreviewResponse(BaseModel):
    total_chunks: int
    chunks: list[PreviewChunkResponse]
    """The first 10."""
    char_count: int
    warnings: list[str]


class AddDocumentsBody(BaseModel):
    file_ids: list[UUID] = Field(min_length=1, max_length=MAX_FILES_PER_REQUEST)


@router.post(
    "/knowledge-files",
    response_model=PendingFileResponse,
    status_code=status.HTTP_201_CREATED,
    max_body_size=UPLOAD_BODY_BYTES,
)
def upload_knowledge_file(
    file: Annotated[UploadFile, File()], caller: AdminDep, services: ServicesDep
) -> PendingFileResponse:
    """Upload one file before choosing its knowledge base. Checked against the workspace's upload limits."""
    limit = services.files.limits_for(caller).max_file_bytes
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise FileTooLargeError(limit)
    return _pending(services.knowledge.upload_file(caller, Upload(filename=file.filename or "untitled", data=data)))


@router.delete("/knowledge-files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def discard_knowledge_file(file_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    """Remove an uploaded file that no document uses yet."""
    services.knowledge.discard_file(caller, FileId(file_id))


@router.post("/knowledge-files/{file_id}/chunk-preview", response_model=ChunkPreviewResponse)
def preview_knowledge_file_chunks(
    file_id: UUID, body: ChunkPreviewBody, caller: AdminDep, services: ServicesDep
) -> ChunkPreviewResponse:
    """Read and cut the file with these settings, without storing anything."""
    preview = services.chunk_preview.preview(caller, FileId(file_id), chunk_settings(body.chunking), body.reader)
    return _preview(preview)


@router.post(
    "/knowledge-bases/{kb_id}/documents/from-files",
    response_model=list[DocumentResponse],
    status_code=status.HTTP_201_CREATED,
)
def add_documents_from_files(
    kb_id: UUID, body: AddDocumentsBody, caller: AdminDep, services: ServicesDep
) -> list[DocumentResponse]:
    """Turn uploaded files into documents of the knowledge base and queue them for indexing."""
    records = services.knowledge.add_documents(caller, KnowledgeBaseId(kb_id), [FileId(i) for i in body.file_ids])
    return [document_response(r) for r in records]


def _pending(file: PendingFile) -> PendingFileResponse:
    return PendingFileResponse(
        id=file.id, name=file.name, extension=file.extension, size_bytes=file.size_bytes, created_at=file.created_at
    )


def _preview(preview: ChunkPreview) -> ChunkPreviewResponse:
    return ChunkPreviewResponse(
        total_chunks=preview.total_chunks,
        chunks=[
            PreviewChunkResponse(
                position=c.position, content=c.content, page=c.page, children=list(c.children), heading=c.heading
            )
            for c in preview.chunks
        ],
        char_count=preview.char_count,
        warnings=list(preview.warnings),
    )
