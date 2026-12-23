"""The system admin's provider keys and the models they lend to workspaces (spec P6-10, section 2b)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, Field, StringConstraints

from controllers.console.admission import SystemAdminDep
from controllers.console.providers import FormFieldResponse, field_response
from enums.providers import ManagedModelKind, ProviderErrorKind
from extensions.dependencies import ServicesDep
from libs.caller import WorkspaceId
from services.managed_models.contracts import ManagedModelId, ModelUpstream, NewManagedModel, SystemCredentialId
from services.system.models import SystemCredentialView, WorkspaceModelsView

router = APIRouter(prefix="/console/api/system", tags=["system"])

MAX_TOKENS = 10**15

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
ModelName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class SystemProviderTypeResponse(BaseModel):
    name: str
    label: str
    model_placeholder: str | None
    credential_schema: list[FormFieldResponse]


class SystemCredentialResponse(BaseModel):
    id: UUID
    provider: str
    label: str
    values: dict[str, str] = Field(description="Secrets are masked.")
    models: int = Field(description="How many workspace models use this key.")


class CreateSystemCredentialRequest(BaseModel):
    provider: str
    label: Label
    values: dict[str, str]


class UpdateSystemCredentialRequest(BaseModel):
    label: Label
    values: dict[str, str] = Field(description="A masked secret keeps the stored one.")


class CheckSystemCredentialRequest(BaseModel):
    kind: ManagedModelKind
    model: ModelName


class SystemCredentialCheckResponse(BaseModel):
    ok: bool
    error_kind: ProviderErrorKind | None
    message: str | None


class ModelUpstreamRequest(BaseModel):
    credential_id: UUID
    upstream_model: ModelName


class AddWorkspaceModelRequest(ModelUpstreamRequest):
    alias: ModelName = Field(description="The name the workspace sees. It cannot be changed later.")
    kind: ManagedModelKind


class TokenLimitRequest(BaseModel):
    monthly_tokens: Annotated[int, Field(ge=0, le=MAX_TOKENS)] | None = Field(description="Empty: no limit.")


class WorkspaceModelResponse(BaseModel):
    id: UUID
    alias: str
    kind: ManagedModelKind
    credential_id: UUID
    credential_label: str
    provider: str
    upstream_model: str


class ModelTokensResponse(BaseModel):
    alias: str
    provider: str
    upstream_model: str
    input_tokens: int
    output_tokens: int


class WorkspaceModelsResponse(BaseModel):
    workspace_name: str
    models: list[WorkspaceModelResponse]
    monthly_tokens: int | None = Field(description="The limit per calendar month (UTC). Empty: no limit.")
    used_tokens: int = Field(description="Input and output tokens used this month.")
    usage: list[ModelTokensResponse]


def _credential(view: SystemCredentialView) -> SystemCredentialResponse:
    return SystemCredentialResponse(
        id=view.id, provider=view.provider, label=view.label, values=dict(view.values), models=view.models
    )


def _workspace_models(view: WorkspaceModelsView) -> WorkspaceModelsResponse:
    return WorkspaceModelsResponse(
        workspace_name=view.workspace_name,
        models=[
            WorkspaceModelResponse(
                id=m.id,
                alias=m.alias,
                kind=m.kind,
                credential_id=m.credential_id,
                credential_label=m.credential_label,
                provider=m.provider,
                upstream_model=m.upstream_model,
            )
            for m in view.models
        ],
        monthly_tokens=view.tokens.limit,
        used_tokens=view.tokens.used,
        usage=[
            ModelTokensResponse(
                alias=u.alias,
                provider=u.provider,
                upstream_model=u.upstream_model,
                input_tokens=u.input_tokens,
                output_tokens=u.output_tokens,
            )
            for u in view.usage
        ],
    )


def _upstream(body: ModelUpstreamRequest) -> ModelUpstream:
    return ModelUpstream(SystemCredentialId(body.credential_id), body.upstream_model)


@router.get("/provider-types", response_model=list[SystemProviderTypeResponse])
def list_system_provider_types(_: SystemAdminDep, services: ServicesDep) -> list[SystemProviderTypeResponse]:
    return [
        SystemProviderTypeResponse(
            name=manifest.name,
            label=manifest.label,
            model_placeholder=manifest.model_placeholder,
            credential_schema=[field_response(f) for f in manifest.credential_schema],
        )
        for manifest in services.system_models.provider_types()
    ]


@router.get("/credentials", response_model=list[SystemCredentialResponse])
def list_system_credentials(_: SystemAdminDep, services: ServicesDep) -> list[SystemCredentialResponse]:
    return [_credential(view) for view in services.system_models.credentials()]


@router.post("/credentials", response_model=SystemCredentialResponse, status_code=status.HTTP_201_CREATED)
def create_system_credential(
    body: CreateSystemCredentialRequest, _: SystemAdminDep, services: ServicesDep
) -> SystemCredentialResponse:
    return _credential(services.system_models.create_credential(body.provider, body.label, body.values))


@router.put("/credentials/{credential_id}", response_model=SystemCredentialResponse)
def update_system_credential(
    credential_id: UUID, body: UpdateSystemCredentialRequest, _: SystemAdminDep, services: ServicesDep
) -> SystemCredentialResponse:
    view = services.system_models.update_credential(SystemCredentialId(credential_id), body.label, body.values)
    return _credential(view)


@router.delete("/credentials/{credential_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_system_credential(credential_id: UUID, _: SystemAdminDep, services: ServicesDep) -> None:
    """Refused with `system_credential_in_use` while a workspace model uses the key."""
    services.system_models.delete_credential(SystemCredentialId(credential_id))


@router.post("/credentials/{credential_id}/check", response_model=SystemCredentialCheckResponse)
def check_system_credential(
    credential_id: UUID, body: CheckSystemCredentialRequest, _: SystemAdminDep, services: ServicesDep
) -> SystemCredentialCheckResponse:
    """One small call to the model with the stored key."""
    result = services.system_models.check(SystemCredentialId(credential_id), body.kind, body.model)
    return SystemCredentialCheckResponse(ok=result.ok, error_kind=result.error_kind, message=result.message)


@router.get("/workspaces/{workspace_id}/models", response_model=WorkspaceModelsResponse)
def get_workspace_models(workspace_id: UUID, _: SystemAdminDep, services: ServicesDep) -> WorkspaceModelsResponse:
    return _workspace_models(services.system_models.workspace(WorkspaceId(workspace_id)))


@router.post(
    "/workspaces/{workspace_id}/models", response_model=WorkspaceModelsResponse, status_code=status.HTTP_201_CREATED
)
def add_workspace_model(
    workspace_id: UUID, body: AddWorkspaceModelRequest, _: SystemAdminDep, services: ServicesDep
) -> WorkspaceModelsResponse:
    model = NewManagedModel(body.alias, body.kind, _upstream(body))
    return _workspace_models(services.system_models.add_model(WorkspaceId(workspace_id), model))


@router.put("/workspaces/{workspace_id}/models/{model_id}", response_model=WorkspaceModelsResponse)
def change_workspace_model(
    workspace_id: UUID, model_id: UUID, body: ModelUpstreamRequest, _: SystemAdminDep, services: ServicesDep
) -> WorkspaceModelsResponse:
    """Agents keep the name they chose and use the new model from their next call."""
    view = services.system_models.change_model(WorkspaceId(workspace_id), ManagedModelId(model_id), _upstream(body))
    return _workspace_models(view)


@router.delete("/workspaces/{workspace_id}/models/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_workspace_model(
    workspace_id: UUID,
    model_id: UUID,
    _: SystemAdminDep,
    services: ServicesDep,
    force: Annotated[bool, Query(description="Remove it although something uses it.")] = False,
) -> None:
    """Refused with `managed_model_in_use` (and what uses it in `used_by`) unless `force`."""
    services.system_models.remove_model(WorkspaceId(workspace_id), ManagedModelId(model_id), force=force)


@router.put("/workspaces/{workspace_id}/monthly-tokens", response_model=WorkspaceModelsResponse)
def set_workspace_monthly_tokens(
    workspace_id: UUID, body: TokenLimitRequest, caller: SystemAdminDep, services: ServicesDep
) -> WorkspaceModelsResponse:
    view = services.system_models.set_token_limit(caller, WorkspaceId(workspace_id), body.monthly_tokens)
    return _workspace_models(view)
