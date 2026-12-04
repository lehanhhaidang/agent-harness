"""Connections to external knowledge services (endpoint, encrypted API key, identity mode)."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from enums.knowledge import IdentityMode
from extensions.dependencies import ServicesDep
from services.external_knowledge.contracts import (
    DEFAULT_TIMEOUT_SECONDS,
    ExternalApiId,
    ExternalApiRecord,
    ExternalApiSettings,
)

router = APIRouter(prefix="/console/api", tags=["external-knowledge"])


class ExternalApiBody(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    endpoint: str = Field(min_length=1, max_length=2048)
    """Base URL; requests go to `{endpoint}/retrieval`."""
    api_key: str = Field(min_length=1, max_length=4096)
    """Sent as a bearer token. On update, the masked key as returned keeps the stored one."""
    identity_mode: IdentityMode = IdentityMode.ID_AND_ROLES
    """What the service is told about who asks: `none`, `id_and_roles`, or `full` (also name, email, …)."""
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS


class ExternalApiResponse(BaseModel):
    id: UUID
    name: str
    endpoint: str
    api_key: str
    """Masked."""
    identity_mode: IdentityMode
    timeout_seconds: int
    knowledge_base_count: int
    created_at: datetime


@router.get("/external-knowledge-apis", response_model=list[ExternalApiResponse])
def list_external_apis(caller: AdminDep, services: ServicesDep) -> list[ExternalApiResponse]:
    return [_response(r) for r in services.external_knowledge.list_apis(caller)]


@router.post("/external-knowledge-apis", response_model=ExternalApiResponse, status_code=status.HTTP_201_CREATED)
def create_external_api(body: ExternalApiBody, caller: AdminDep, services: ServicesDep) -> ExternalApiResponse:
    """The endpoint is probed first; an unreachable endpoint, a missing `/retrieval`, or a refused key is rejected."""
    return _response(services.external_knowledge.create(caller, _settings(body)))


@router.get("/external-knowledge-apis/{api_id}", response_model=ExternalApiResponse)
def get_external_api(api_id: UUID, caller: AdminDep, services: ServicesDep) -> ExternalApiResponse:
    return _response(services.external_knowledge.get(caller, ExternalApiId(api_id)))


@router.put("/external-knowledge-apis/{api_id}", response_model=ExternalApiResponse)
def update_external_api(
    api_id: UUID, body: ExternalApiBody, caller: AdminDep, services: ServicesDep
) -> ExternalApiResponse:
    return _response(services.external_knowledge.update(caller, ExternalApiId(api_id), _settings(body)))


@router.delete("/external-knowledge-apis/{api_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_external_api(api_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    """Refused while a knowledge base uses the connection."""
    services.external_knowledge.delete(caller, ExternalApiId(api_id))


def _settings(body: ExternalApiBody) -> ExternalApiSettings:
    return ExternalApiSettings(
        name=body.name,
        endpoint=body.endpoint,
        api_key=body.api_key,
        identity_mode=body.identity_mode,
        timeout_seconds=body.timeout_seconds,
    )


def _response(record: ExternalApiRecord) -> ExternalApiResponse:
    return ExternalApiResponse(
        id=record.id,
        name=record.name,
        endpoint=record.endpoint,
        api_key=record.masked_api_key,
        identity_mode=record.identity_mode,
        timeout_seconds=record.timeout_seconds,
        knowledge_base_count=record.knowledge_base_count,
        created_at=record.created_at,
    )
