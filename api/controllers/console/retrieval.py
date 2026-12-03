"""Retrieval testing: what an end user with given roles would get for a question."""

from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from enums.knowledge import RetrievalMethod
from extensions.dependencies import ServicesDep
from libs.caller import RoleId
from services.knowledge.contracts import KnowledgeBaseId
from services.retrieval.contracts import MAX_QUERY_CHARS, RetrievalResult, RetrievalWarning, RetrievedChunk

router = APIRouter(prefix="/console/api", tags=["retrieval"])


class RetrievalTestBody(BaseModel):
    query: str = Field(min_length=1, max_length=MAX_QUERY_CHARS)
    role_ids: list[UUID] = Field(min_length=1, max_length=50)
    """Search as an end user holding these roles."""


class MatchedChildResponse(BaseModel):
    segment_id: UUID
    content: str
    score: float


class RetrievedChunkResponse(BaseModel):
    document_id: UUID
    document_name: str
    segment_id: UUID
    content: str
    position: int
    page: int | None
    score: float
    vector_score: float | None
    keyword_score: float | None
    children: list[MatchedChildResponse]


class RetrievalTestResponse(BaseModel):
    method: RetrievalMethod
    warnings: list[RetrievalWarning]
    chunks: list[RetrievedChunkResponse]


@router.post("/knowledge-bases/{kb_id}/retrieval-test", response_model=RetrievalTestResponse)
def test_retrieval(
    kb_id: UUID, body: RetrievalTestBody, caller: AdminDep, services: ServicesDep
) -> RetrievalTestResponse:
    result = services.retrieval.test(caller, KnowledgeBaseId(kb_id), [RoleId(r) for r in body.role_ids], body.query)
    return _result(result)


def _result(result: RetrievalResult) -> RetrievalTestResponse:
    return RetrievalTestResponse(
        method=result.method, warnings=list(result.warnings), chunks=[_chunk(c) for c in result.chunks]
    )


def _chunk(chunk: RetrievedChunk) -> RetrievedChunkResponse:
    return RetrievedChunkResponse(
        document_id=chunk.document_id,
        document_name=chunk.document_name,
        segment_id=chunk.segment_id,
        content=chunk.content,
        position=chunk.position,
        page=chunk.page,
        score=chunk.score,
        vector_score=chunk.vector_score,
        keyword_score=chunk.keyword_score,
        children=[
            MatchedChildResponse(segment_id=c.segment_id, content=c.content, score=c.score) for c in chunk.children
        ],
    )
