"""Embedding providers: which can embed, and a test call that reports the vector dimension."""

from fastapi import APIRouter
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from enums.providers import ProviderErrorKind
from extensions.dependencies import ServicesDep

router = APIRouter(prefix="/console/api/embedding-providers", tags=["embeddings"])


class EmbeddingProviderResponse(BaseModel):
    name: str
    label: str
    configured: bool
    models: list[str] = Field(default_factory=list, description="The only choices when not empty.")
    suggested_models: list[str] = Field(
        default_factory=list, description="Models to offer; the first is the suggested default. Others may be entered."
    )
    """Credentials are saved on the model provider of the same name."""


class EmbeddingCheckBody(BaseModel):
    model: str = Field(min_length=1, max_length=200)


class EmbeddingCheckResponse(BaseModel):
    ok: bool
    dimension: int | None
    error_kind: ProviderErrorKind | None
    message: str | None


@router.get("", response_model=list[EmbeddingProviderResponse])
def list_embedding_providers(caller: AdminDep, services: ServicesDep) -> list[EmbeddingProviderResponse]:
    return [
        EmbeddingProviderResponse(
            name=p.name,
            label=p.label,
            configured=p.configured,
            models=list(p.models),
            suggested_models=list(p.suggested_models),
        )
        for p in services.embeddings.list_providers(caller)
    ]


@router.post("/{provider}/check", response_model=EmbeddingCheckResponse)
def check_embedding_model(
    provider: str, body: EmbeddingCheckBody, caller: AdminDep, services: ServicesDep
) -> EmbeddingCheckResponse:
    """Embed one short text with the saved credentials. Costs a few tokens, which are recorded as usage."""
    check = services.embeddings.check(caller, provider, body.model)
    return EmbeddingCheckResponse(
        ok=check.ok, dimension=check.dimension, error_kind=check.error_kind, message=check.message
    )
