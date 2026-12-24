"""Saved credentials for the HTTP requests of workflows."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from enums.http_credentials import HttpCredentialKind
from extensions.dependencies import ServicesDep
from services.http_credentials.contracts import HttpCredentialId, HttpCredentialView
from services.http_credentials.service import MAX_HEADERS, MAX_HOST_LENGTH, MAX_HOSTS, MAX_NAME_LENGTH

router = APIRouter(prefix="/console/api/http-credentials", tags=["http-credentials"])

type Hosts = Annotated[list[Annotated[str, Field(max_length=MAX_HOST_LENGTH)]], Field(max_length=MAX_HOSTS)]
type Values = Annotated[dict[str, Annotated[str, Field(max_length=8000)]], Field(max_length=MAX_HEADERS)]


class CreateHttpCredentialBody(BaseModel):
    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)
    kind: HttpCredentialKind
    allowed_hosts: Hosts = Field(description="Hosts it may be sent to; `*.example.com` allows subdomains.")
    values: Values = Field(
        description="`bearer`: token. `basic`: username, password. `header` and `query`: name, value. "
        "`headers`: up to 10 header names with their values. `oauth2_client`: token_url, client_id, client_secret, "
        "scope, client_auth (`header` or `body`)."
    )


class UpdateHttpCredentialBody(BaseModel):
    """Only the sent fields change. Allowing another host needs the secret entered again."""

    name: str | None = Field(default=None, min_length=1, max_length=MAX_NAME_LENGTH)
    allowed_hosts: Hosts | None = None
    values: Values | None = Field(default=None, description="A masked secret keeps the stored one.")


class HttpCredentialUseResponse(BaseModel):
    id: UUID
    name: str


class HttpCredentialResponse(BaseModel):
    id: UUID
    name: str
    kind: HttpCredentialKind
    allowed_hosts: list[str]
    values: dict[str, str] = Field(description="Secrets are masked.")
    used_by: list[HttpCredentialUseResponse] = Field(description="Workflows whose draft or live version uses it.")
    created_at: datetime
    updated_at: datetime


def _credential(view: HttpCredentialView) -> HttpCredentialResponse:
    record = view.record
    return HttpCredentialResponse(
        id=record.id,
        name=record.name,
        kind=record.kind,
        allowed_hosts=list(record.allowed_hosts),
        values=dict(view.values),
        used_by=[HttpCredentialUseResponse(id=use.id, name=use.name) for use in view.used_by],
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


@router.get("", response_model=list[HttpCredentialResponse])
def list_http_credentials(caller: AdminDep, services: ServicesDep) -> list[HttpCredentialResponse]:
    return [_credential(view) for view in services.http_credentials.all(caller)]


@router.post("", response_model=HttpCredentialResponse, status_code=status.HTTP_201_CREATED)
def create_http_credential(
    body: CreateHttpCredentialBody, caller: AdminDep, services: ServicesDep
) -> HttpCredentialResponse:
    view = services.http_credentials.create(caller, body.name, body.kind, body.allowed_hosts, body.values)
    return _credential(view)


@router.patch("/{credential_id}", response_model=HttpCredentialResponse)
def update_http_credential(
    credential_id: UUID, body: UpdateHttpCredentialBody, caller: AdminDep, services: ServicesDep
) -> HttpCredentialResponse:
    view = services.http_credentials.update(
        caller, HttpCredentialId(credential_id), body.name, body.allowed_hosts, body.values
    )
    return _credential(view)


@router.delete("/{credential_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_http_credential(credential_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    """Refused with `http_credential_in_use` while a workflow uses it."""
    services.http_credentials.delete(caller, HttpCredentialId(credential_id))
