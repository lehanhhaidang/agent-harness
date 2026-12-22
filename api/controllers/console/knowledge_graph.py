"""A knowledge base's graph: its settings, how much of it is built, and rebuilding."""

from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from extensions.dependencies import ServicesDep
from services.knowledge.contracts import KnowledgeBaseId
from services.knowledge_graph.contracts import MAX_GUIDANCE_CHARS, GraphOverview, GraphSettings

router = APIRouter(prefix="/console/api/knowledge-bases/{kb_id}/graph", tags=["knowledge"])


class KnowledgeGraphBody(BaseModel):
    enabled: bool = False
    provider: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=200)
    guidance: str = Field(default="", max_length=MAX_GUIDANCE_CHARS)
    """What to look for in the documents; empty uses a general list."""


class KnowledgeGraphResponse(BaseModel):
    enabled: bool
    provider: str | None
    model: str | None
    guidance: str
    ready: int
    """Documents in the graph, the outdated ones included."""
    building: int
    failed: int
    waiting: int
    outdated: int
    """Built with another model or other guidance."""
    passages: int
    """About how many model calls building everything takes."""
    passages_to_build: int
    error: str | None


@router.get("", response_model=KnowledgeGraphResponse)
def get_knowledge_graph(kb_id: UUID, caller: AdminDep, services: ServicesDep) -> KnowledgeGraphResponse:
    return _response(services.knowledge_graphs.overview(caller, KnowledgeBaseId(kb_id)))


@router.put("", response_model=KnowledgeGraphResponse)
def save_knowledge_graph(
    kb_id: UUID, body: KnowledgeGraphBody, caller: AdminDep, services: ServicesDep
) -> KnowledgeGraphResponse:
    """Turning it on sends every passage of the documents not in the graph yet to the chosen model."""
    settings = GraphSettings(body.enabled, body.provider, body.model, body.guidance)
    return _response(services.knowledge_graphs.save(caller, KnowledgeBaseId(kb_id), settings))


@router.post("/rebuild", response_model=KnowledgeGraphResponse)
def rebuild_knowledge_graph(kb_id: UUID, caller: AdminDep, services: ServicesDep) -> KnowledgeGraphResponse:
    """Build failed and outdated documents again."""
    return _response(services.knowledge_graphs.rebuild(caller, KnowledgeBaseId(kb_id)))


def _response(overview: GraphOverview) -> KnowledgeGraphResponse:
    settings = overview.settings
    return KnowledgeGraphResponse(
        enabled=settings.enabled,
        provider=settings.provider,
        model=settings.model,
        guidance=settings.guidance,
        ready=overview.ready,
        building=overview.building,
        failed=overview.failed,
        waiting=overview.waiting,
        outdated=overview.outdated,
        passages=overview.passages,
        passages_to_build=overview.passages_to_build,
        error=overview.error,
    )
