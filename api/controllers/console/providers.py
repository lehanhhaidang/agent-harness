"""Model providers: installed plugins, custom OpenAI-compatible providers, encrypted credentials, and checks."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from extensions.dependencies import ServicesDep
from services.providers.contracts import (
    ConnectionCheck,
    CustomProviderId,
    CustomProviderInput,
    CustomProviderSummary,
    FormField,
    MaskedCredentials,
    ProviderSummary,
)
from services.providers.windows import ContextWindowView

router = APIRouter(prefix="/console/api/providers", tags=["providers"])


class FormFieldResponse(BaseModel):
    name: str
    label: str
    type: str
    required: bool
    default: str | None
    placeholder: str | None
    help: str | None
    options: list[str]
    is_address: bool = Field(description="Where the secrets are sent: when it changes, they must be entered again.")


class ProviderResponse(BaseModel):
    name: str
    label: str
    description: str
    configured: bool
    model_placeholder: str | None
    suggested_models: list[str] = Field(default_factory=list)
    is_custom: bool = False
    custom_id: UUID | None = None
    is_managed: bool = Field(default=False, description="Lent by the system admin; nothing here can be changed.")
    embedding_models: list[str] = Field(default_factory=list)
    rerank_models: list[str] = Field(default_factory=list)
    credential_schema: list[FormFieldResponse]
    parameter_schema: list[FormFieldResponse]


class CustomProviderResponse(BaseModel):
    id: UUID
    provider: str
    slug: str
    label: str
    base_url: str
    has_api_key: bool
    masked_api_key: str | None
    models: list[str]
    created_at: datetime
    updated_at: datetime


class CustomProviderCreateRequest(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    base_url: str = Field(min_length=1, max_length=2048)
    api_key: str | None = Field(default=None, max_length=512)
    models: list[str] = Field(default_factory=list)


class CustomProviderUpdateRequest(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    base_url: str = Field(min_length=1, max_length=2048)
    api_key: str | None = Field(
        default=None,
        max_length=512,
        description="Omit or send masked echo to keep the stored key; send empty string to clear it.",
    )
    models: list[str] = Field(default_factory=list)


class CustomProviderCheckRequest(BaseModel):
    model: str = Field(min_length=1, max_length=200)
    base_url: str | None = Field(default=None, max_length=2048)
    api_key: str | None = Field(default=None, max_length=512)


class CredentialsResponse(BaseModel):
    provider: str
    values: dict[str, str] = Field(description="Secret fields are masked. Send a masked value back to keep it.")


class CredentialsRequest(BaseModel):
    values: dict[str, str]


class ConnectionCheckRequest(BaseModel):
    model: str = Field(min_length=1, max_length=200)
    values: dict[str, str] | None = Field(
        default=None, description="Unsaved values to check; omit to check saved ones."
    )


class ConnectionCheckResponse(BaseModel):
    ok: bool
    error_kind: str | None
    message: str | None


class ProviderModelRequest(BaseModel):
    model: str = Field(min_length=1, max_length=200)


class ProviderModelsResponse(BaseModel):
    models: list[str]


class ContextWindowRequest(BaseModel):
    model: str = Field(min_length=1, max_length=200)
    tokens: int | None = Field(
        default=None, ge=1_000, le=20_000_000, description="None goes back to the detected window."
    )


class ContextWindowResponse(BaseModel):
    entered: int | None = Field(description="What an admin entered for this workspace.")
    detected: int | None = Field(description="What the provider or the model registry says.")
    used: int


def field_response(spec: FormField) -> FormFieldResponse:
    return FormFieldResponse(
        name=spec.name,
        label=spec.label,
        type=spec.type.value,
        required=spec.required,
        default=spec.default,
        placeholder=spec.placeholder,
        help=spec.help,
        options=list(spec.options),
        is_address=spec.is_address,
    )


def _provider(summary: ProviderSummary) -> ProviderResponse:
    manifest = summary.manifest
    return ProviderResponse(
        name=manifest.name,
        label=manifest.label,
        description=manifest.description,
        configured=summary.configured,
        model_placeholder=manifest.model_placeholder,
        suggested_models=list(manifest.suggested_models),
        is_custom=summary.is_custom,
        custom_id=summary.custom_id,
        is_managed=summary.is_managed,
        embedding_models=list(summary.embedding_models),
        rerank_models=list(summary.rerank_models),
        credential_schema=[field_response(f) for f in manifest.credential_schema],
        parameter_schema=[field_response(f) for f in manifest.parameter_schema],
    )


def _custom_provider(summary: CustomProviderSummary) -> CustomProviderResponse:
    return CustomProviderResponse(
        id=summary.id,
        provider=summary.provider,
        slug=summary.slug,
        label=summary.label,
        base_url=summary.base_url,
        has_api_key=summary.has_api_key,
        masked_api_key=summary.masked_api_key,
        models=list(summary.models),
        created_at=summary.created_at,
        updated_at=summary.updated_at,
    )


def _credentials(masked: MaskedCredentials) -> CredentialsResponse:
    return CredentialsResponse(provider=masked.provider, values=dict(masked.values))


def _check(result: ConnectionCheck) -> ConnectionCheckResponse:
    kind = result.error_kind.value if result.error_kind else None
    return ConnectionCheckResponse(ok=result.ok, error_kind=kind, message=result.message)


@router.get("", response_model=list[ProviderResponse])
def list_providers(caller: AdminDep, services: ServicesDep) -> list[ProviderResponse]:
    return [_provider(summary) for summary in services.providers.list(caller)]


@router.get("/custom", response_model=list[CustomProviderResponse])
def list_custom_providers(caller: AdminDep, services: ServicesDep) -> list[CustomProviderResponse]:
    return [_custom_provider(item) for item in services.providers.list_custom(caller)]


@router.post("/custom", response_model=CustomProviderResponse, status_code=status.HTTP_201_CREATED)
def create_custom_provider(
    body: CustomProviderCreateRequest, caller: AdminDep, services: ServicesDep
) -> CustomProviderResponse:
    data = CustomProviderInput(
        label=body.label,
        base_url=body.base_url,
        models=tuple(body.models),
        api_key=body.api_key,
    )
    return _custom_provider(services.providers.create_custom(caller, data))


@router.patch("/custom/{provider_id}", response_model=CustomProviderResponse)
def update_custom_provider(
    provider_id: UUID, body: CustomProviderUpdateRequest, caller: AdminDep, services: ServicesDep
) -> CustomProviderResponse:
    data = CustomProviderInput(
        label=body.label,
        base_url=body.base_url,
        models=tuple(body.models),
        api_key=body.api_key,
    )
    return _custom_provider(services.providers.update_custom(caller, CustomProviderId(provider_id), data))


@router.delete("/custom/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_custom_provider(provider_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    services.providers.delete_custom(caller, CustomProviderId(provider_id))


@router.post("/custom/{provider_id}/check", response_model=ConnectionCheckResponse)
def check_custom_provider(
    provider_id: UUID, body: CustomProviderCheckRequest, caller: AdminDep, services: ServicesDep
) -> ConnectionCheckResponse:
    """Makes one real, minimal request to the custom OpenAI-compatible endpoint."""
    return _check(
        services.providers.check_custom(
            caller,
            CustomProviderId(provider_id),
            body.model,
            base_url=body.base_url,
            api_key=body.api_key,
        )
    )


@router.get("/{provider}/credentials", response_model=CredentialsResponse)
def get_credentials(provider: str, caller: AdminDep, services: ServicesDep) -> CredentialsResponse:
    return _credentials(services.providers.get_credentials(caller, provider))


@router.put("/{provider}/credentials", response_model=CredentialsResponse)
def save_credentials(
    provider: str, body: CredentialsRequest, caller: AdminDep, services: ServicesDep
) -> CredentialsResponse:
    return _credentials(services.providers.save_credentials(caller, provider, body.values))


@router.delete("/{provider}/credentials", status_code=status.HTTP_204_NO_CONTENT)
def delete_credentials(provider: str, caller: AdminDep, services: ServicesDep) -> None:
    services.providers.delete_credentials(caller, provider)


@router.post("/{provider}/check", response_model=ConnectionCheckResponse)
def check_connection(
    provider: str, body: ConnectionCheckRequest, caller: AdminDep, services: ServicesDep
) -> ConnectionCheckResponse:
    """Makes one real, minimal request to the provider (a few tokens)."""
    return _check(services.providers.check_connection(caller, provider, body.model, body.values))


@router.post("/{provider}/models", response_model=ProviderModelsResponse)
def add_provider_model(
    provider: str, body: ProviderModelRequest, caller: AdminDep, services: ServicesDep
) -> ProviderModelsResponse:
    """Save a model ID into this workspace's dropdown list for `provider`."""
    return ProviderModelsResponse(models=list(services.providers.add_model(caller, provider, body.model)))


@router.delete("/{provider}/models/{model:path}", response_model=ProviderModelsResponse)
def remove_provider_model(provider: str, model: str, caller: AdminDep, services: ServicesDep) -> ProviderModelsResponse:
    """Remove a model ID from this workspace's dropdown list for `provider`."""
    return ProviderModelsResponse(models=list(services.providers.remove_model(caller, provider, model)))


def _window(view: ContextWindowView) -> ContextWindowResponse:
    return ContextWindowResponse(entered=view.entered, detected=view.detected, used=view.used)


@router.get("/{provider}/context-window", response_model=ContextWindowResponse)
def get_context_window(
    provider: str, model: Annotated[str, Query(min_length=1, max_length=200)], caller: AdminDep, services: ServicesDep
) -> ContextWindowResponse:
    """How many tokens the model accepts at once."""
    return _window(services.context_windows.view(caller, provider, model))


@router.put("/{provider}/context-window", response_model=ContextWindowResponse)
def save_context_window(
    provider: str, body: ContextWindowRequest, caller: AdminDep, services: ServicesDep
) -> ContextWindowResponse:
    """Enter the window of a model for this workspace, for one that is not detected or detected wrongly."""
    return _window(services.context_windows.save(caller, provider, body.model.strip(), body.tokens))
