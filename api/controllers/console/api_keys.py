"""API keys of `api` deployments: create (secret shown once), list, and revoke."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from enums.deployments import ApiKeyIdentityMode
from extensions.dependencies import ServicesDep
from libs.caller import DeploymentId, RoleId
from services.api_keys.contracts import ApiKeyId, ApiKeyRecord

router = APIRouter(prefix="/console/api", tags=["api keys"])


class ApiKeyBody(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    identity_mode: ApiKeyIdentityMode
    role_ids: list[UUID] = Field(default_factory=list, description="Required for `fixed_roles`; empty otherwise.")


class ApiKeyResponse(BaseModel):
    id: UUID
    name: str
    identity_mode: ApiKeyIdentityMode
    role_ids: list[UUID]
    key_prefix: str
    created_at: datetime
    last_used_at: datetime | None


class CreatedApiKeyResponse(ApiKeyResponse):
    secret: str = Field(description="The full key. Shown only in this response; store it now.")


def _key(record: ApiKeyRecord) -> ApiKeyResponse:
    return ApiKeyResponse(
        id=record.id,
        name=record.name,
        identity_mode=record.identity_mode,
        role_ids=list(record.role_ids),
        key_prefix=record.key_prefix,
        created_at=record.created_at,
        last_used_at=record.last_used_at,
    )


@router.post(
    "/deployments/{deployment_id}/api-keys",
    response_model=CreatedApiKeyResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_api_key(
    deployment_id: UUID, body: ApiKeyBody, caller: AdminDep, services: ServicesDep
) -> CreatedApiKeyResponse:
    """Create a key for an `api` deployment. The secret is returned once and never stored."""
    created = services.api_keys.create(
        caller,
        DeploymentId(deployment_id),
        name=body.name,
        identity_mode=body.identity_mode,
        role_ids=tuple(RoleId(role_id) for role_id in body.role_ids),
    )
    return CreatedApiKeyResponse(**_key(created.record).model_dump(), secret=created.secret)


@router.get("/deployments/{deployment_id}/api-keys", response_model=list[ApiKeyResponse])
def list_api_keys(deployment_id: UUID, caller: AdminDep, services: ServicesDep) -> list[ApiKeyResponse]:
    """The deployment's keys, without their secrets."""
    return [_key(record) for record in services.api_keys.list_keys(caller, DeploymentId(deployment_id))]


@router.delete("/deployments/{deployment_id}/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_api_key(deployment_id: UUID, key_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    """Revoke a key; requests with it fail from the next one on."""
    services.api_keys.revoke(caller, DeploymentId(deployment_id), ApiKeyId(key_id))
