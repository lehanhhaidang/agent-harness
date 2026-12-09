"""Model providers: installed plugins, encrypted credentials, and connection checks."""

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from extensions.dependencies import ServicesDep
from services.providers.contracts import ConnectionCheck, FormField, MaskedCredentials, ProviderSummary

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


class ProviderResponse(BaseModel):
    name: str
    label: str
    description: str
    configured: bool
    model_placeholder: str | None
    credential_schema: list[FormFieldResponse]
    parameter_schema: list[FormFieldResponse]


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
    )


def _provider(summary: ProviderSummary) -> ProviderResponse:
    manifest = summary.manifest
    return ProviderResponse(
        name=manifest.name,
        label=manifest.label,
        description=manifest.description,
        configured=summary.configured,
        model_placeholder=manifest.model_placeholder,
        credential_schema=[field_response(f) for f in manifest.credential_schema],
        parameter_schema=[field_response(f) for f in manifest.parameter_schema],
    )


def _credentials(masked: MaskedCredentials) -> CredentialsResponse:
    return CredentialsResponse(provider=masked.provider, values=dict(masked.values))


def _check(result: ConnectionCheck) -> ConnectionCheckResponse:
    kind = result.error_kind.value if result.error_kind else None
    return ConnectionCheckResponse(ok=result.ok, error_kind=kind, message=result.message)


@router.get("", response_model=list[ProviderResponse])
def list_providers(caller: AdminDep, services: ServicesDep) -> list[ProviderResponse]:
    return [_provider(summary) for summary in services.providers.list(caller)]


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
