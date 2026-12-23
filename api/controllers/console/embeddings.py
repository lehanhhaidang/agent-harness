"""Embedding providers: which can embed, and a test call that reports the vector dimension."""

from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from controllers.console.admission import AdminDep
from enums.providers import ProviderErrorKind
from extensions.dependencies import ServicesDep
from services.embeddings.contracts import DefaultEmbedding, EmbeddingModelChoice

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


class EmbeddingModelBody(BaseModel):
    provider: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class DefaultEmbeddingResponse(BaseModel):
    embedding: EmbeddingModelBody | None = Field(description="What a new base starts with. Empty: keywords only.")
    automatic: bool = Field(description="No admin chose it, or the chosen one cannot be used now.")


class SetDefaultEmbeddingBody(BaseModel):
    embedding: EmbeddingModelBody | None = Field(description="Empty: choose automatically.")


class SetDefaultEmbeddingResponse(BaseModel):
    ok: bool = Field(description="False: the test call failed and nothing was saved.")
    error_kind: ProviderErrorKind | None
    default: DefaultEmbeddingResponse


def _default(default: DefaultEmbedding) -> DefaultEmbeddingResponse:
    choice = default.choice
    return DefaultEmbeddingResponse(
        embedding=EmbeddingModelBody(provider=choice.provider, model=choice.model) if choice else None,
        automatic=default.automatic,
    )


@router.get("/default", response_model=DefaultEmbeddingResponse)
def get_default_embedding(caller: AdminDep, services: ServicesDep) -> DefaultEmbeddingResponse:
    return _default(services.embeddings.default(caller))


@router.put("/default", response_model=SetDefaultEmbeddingResponse)
def set_default_embedding(
    body: SetDefaultEmbeddingBody, caller: AdminDep, services: ServicesDep
) -> SetDefaultEmbeddingResponse:
    """Embeds one short text first and saves only when that works. Existing knowledge bases do not change."""
    chosen = EmbeddingModelChoice(body.embedding.provider, body.embedding.model) if body.embedding else None
    check = services.embeddings.set_default(caller, chosen)
    return SetDefaultEmbeddingResponse(
        ok=check.ok, error_kind=check.error_kind, default=_default(services.embeddings.default(caller))
    )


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
