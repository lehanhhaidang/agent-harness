"""Retrieval testing, and which knowledge bases an app answers from."""

from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field, StrictFloat, StrictStr

from controllers.console.admission import AdminDep
from domain.knowledge.properties import MAX_CONDITIONS, PropertyCondition
from enums.knowledge import FusionMode, PropertyOperator, RetrievalMethod, RetrievalMode
from extensions.dependencies import ServicesDep
from libs.caller import AppId
from services.knowledge.app_knowledge import MAX_KNOWLEDGE_BASES_PER_APP
from services.knowledge.contracts import AppKnowledge, AppRetrievalSettings, KnowledgeBaseId, RetrievalSettings
from services.knowledge.validation import MAX_TOP_K
from services.retrieval.contracts import (
    MAX_QUERY_CHARS,
    RetrievalResult,
    RetrievalWarning,
    RetrievedChunk,
)

router = APIRouter(prefix="/console/api", tags=["retrieval"])


class PropertyConditionBody(BaseModel):
    """One condition on a document property. A document without a value matches only `empty` or with `or_empty`."""

    field: str = Field(max_length=40)
    operator: PropertyOperator
    value: StrictStr | StrictFloat | list[StrictStr] | None = None
    """A list for `in`, nothing for `empty` and `not_empty`; dates are `YYYY-MM-DD` or `today` (in UTC)."""
    or_empty: bool = False


def _condition(body: PropertyConditionBody) -> PropertyCondition:
    value = tuple(body.value) if isinstance(body.value, list) else body.value
    return PropertyCondition(body.field, body.operator, value, or_empty=body.or_empty)


def _condition_body(condition: PropertyCondition) -> PropertyConditionBody:
    value = list(condition.value) if isinstance(condition.value, tuple) else condition.value
    return PropertyConditionBody(
        field=condition.field, operator=condition.operator, value=value, or_empty=condition.or_empty
    )


class RetrievalTestBody(BaseModel):
    query: str = Field(min_length=1, max_length=MAX_QUERY_CHARS)
    method: RetrievalMethod = RetrievalMethod.HYBRID
    fusion_mode: FusionMode = FusionMode.RRF
    vector_weight: float = Field(default=0.7, ge=0.0, le=1.0)
    top_k: int = Field(default=4, ge=1, le=MAX_TOP_K)
    score_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    rerank_enabled: bool = False
    rerank_provider: str | None = Field(default=None, max_length=64)
    rerank_model: str | None = Field(default=None, max_length=200)
    filters: list[PropertyConditionBody] = Field(default_factory=list, max_length=MAX_CONDITIONS)
    """Search only documents that match every condition."""


class MatchedChildResponse(BaseModel):
    segment_id: UUID
    content: str
    score: float
    heading: str


class RetrievedChunkResponse(BaseModel):
    document_id: UUID | None
    """None for a record from an external knowledge base."""
    document_name: str
    segment_id: UUID | None
    content: str
    position: int
    page: int | None
    score: float
    vector_score: float | None
    keyword_score: float | None
    children: list[MatchedChildResponse]
    heading: str
    """Path of the chunk's section, such as "Chapter 1 > Leave"; empty when it has none."""
    from_graph: bool
    """Added by the knowledge graph; such a chunk has no search score."""


class KnowledgeRelationResponse(BaseModel):
    source: str
    target: str
    description: str


class RetrievalTestResponse(BaseModel):
    method: RetrievalMethod | None
    """The method used; None for an external knowledge base, whose service decides."""
    warnings: list[RetrievalWarning]
    chunks: list[RetrievedChunkResponse]
    relations: list[KnowledgeRelationResponse]


class RerankProviderResponse(BaseModel):
    name: str
    label: str
    configured: bool
    model_placeholder: str
    models: list[str] = Field(default_factory=list, description="The only choices when not empty.")


@router.get("/rerank-providers", response_model=list[RerankProviderResponse])
def list_rerank_providers(caller: AdminDep, services: ServicesDep) -> list[RerankProviderResponse]:
    return [
        RerankProviderResponse(
            name=p.name,
            label=p.label,
            configured=p.configured,
            model_placeholder=p.model_placeholder,
            models=list(p.models),
        )
        for p in services.rerank.list_providers(caller)
    ]


@router.post("/knowledge-bases/{kb_id}/retrieval-test", response_model=RetrievalTestResponse)
def test_retrieval(
    kb_id: UUID, body: RetrievalTestBody, caller: AdminDep, services: ServicesDep
) -> RetrievalTestResponse:
    result = services.retrieval.test(
        caller,
        KnowledgeBaseId(kb_id),
        body.query,
        RetrievalSettings(
            method=body.method,
            fusion_mode=body.fusion_mode,
            vector_weight=body.vector_weight,
            top_k=body.top_k,
            score_threshold=body.score_threshold,
            rerank_enabled=body.rerank_enabled,
            rerank_provider=body.rerank_provider,
            rerank_model=body.rerank_model,
        ),
        [_condition(c) for c in body.filters],
    )
    return _result(result)


def _result(result: RetrievalResult) -> RetrievalTestResponse:
    return RetrievalTestResponse(
        method=result.method,
        warnings=list(result.warnings),
        chunks=[_chunk(c) for c in result.chunks],
        relations=[
            KnowledgeRelationResponse(source=r.source, target=r.target, description=r.description)
            for r in result.relations
        ],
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
            MatchedChildResponse(segment_id=c.segment_id, content=c.content, score=c.score, heading=c.heading)
            for c in chunk.children
        ],
        heading=chunk.heading,
        from_graph=chunk.from_graph,
    )


# ---------- app knowledge ----------


class AppRetrievalBody(BaseModel):
    method: RetrievalMethod = RetrievalMethod.HYBRID
    fusion_mode: FusionMode = FusionMode.RRF
    vector_weight: float = Field(default=0.7, ge=0.0, le=1.0)
    top_k: int = 4
    score_threshold: float | None = None
    rerank_enabled: bool = False
    rerank_provider: str | None = Field(default=None, max_length=64)
    rerank_model: str | None = Field(default=None, max_length=200)
    show_sources: bool = True
    retrieval_mode: RetrievalMode = RetrievalMode.AUTOMATIC
    query_rewrite_enabled: bool = True


class AppKnowledgeFilterBody(BaseModel):
    knowledge_base_id: UUID
    conditions: list[PropertyConditionBody] = Field(max_length=MAX_CONDITIONS)


class AppKnowledgeBody(BaseModel):
    knowledge_base_ids: list[UUID] = Field(default_factory=list, max_length=MAX_KNOWLEDGE_BASES_PER_APP)
    retrieval: AppRetrievalBody = Field(default_factory=AppRetrievalBody)
    filters: list[AppKnowledgeFilterBody] = Field(default_factory=list, max_length=MAX_KNOWLEDGE_BASES_PER_APP)
    """Conditions on document properties, per linked base, applied to every search of the app."""


@router.get("/apps/{app_id}/knowledge", response_model=AppKnowledgeBody)
def get_app_knowledge(app_id: UUID, caller: AdminDep, services: ServicesDep) -> AppKnowledgeBody:
    return _knowledge(services.app_knowledge.get(caller, AppId(app_id)))


@router.put("/apps/{app_id}/knowledge", response_model=AppKnowledgeBody)
def set_app_knowledge(
    app_id: UUID, body: AppKnowledgeBody, caller: AdminDep, services: ServicesDep
) -> AppKnowledgeBody:
    """Replace the app's knowledge bases (in answer order) and how their results are merged."""
    knowledge = AppKnowledge(
        knowledge_base_ids=tuple(KnowledgeBaseId(i) for i in body.knowledge_base_ids),
        retrieval=AppRetrievalSettings(**body.retrieval.model_dump()),
        filters={
            KnowledgeBaseId(f.knowledge_base_id): tuple(_condition(c) for c in f.conditions) for f in body.filters
        },
    )
    return _knowledge(services.app_knowledge.set(caller, AppId(app_id), knowledge))


def _knowledge(knowledge: AppKnowledge) -> AppKnowledgeBody:
    r = knowledge.retrieval
    return AppKnowledgeBody(
        knowledge_base_ids=list(knowledge.knowledge_base_ids),
        retrieval=AppRetrievalBody(
            method=r.method,
            fusion_mode=r.fusion_mode,
            vector_weight=r.vector_weight,
            top_k=r.top_k,
            score_threshold=r.score_threshold,
            rerank_enabled=r.rerank_enabled,
            rerank_provider=r.rerank_provider,
            rerank_model=r.rerank_model,
            show_sources=r.show_sources,
            retrieval_mode=r.retrieval_mode,
            query_rewrite_enabled=r.query_rewrite_enabled,
        ),
        filters=[
            AppKnowledgeFilterBody(knowledge_base_id=kb_id, conditions=[_condition_body(c) for c in conditions])
            for kb_id, conditions in knowledge.filters.items()
        ],
    )
