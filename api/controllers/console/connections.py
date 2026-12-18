"""Channel connections of the workspace: bots of messaging platforms, stored once (spec P4-08, part A)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from controllers.console.providers import FormFieldResponse, field_response
from enums.channels import ChannelReceiveMode
from extensions.dependencies import ServicesDep
from services.channels.contracts import ChannelPluginManifest, ConnectionId, ConnectionView
from services.channels.service import MAX_NAME_LENGTH

router = APIRouter(prefix="/console/api", tags=["connections"])


class ChannelResponse(BaseModel):
    name: str
    label: str
    description: str
    credential_schema: list[FormFieldResponse]
    max_message_length: int
    buttons: bool
    receive_modes: list[ChannelReceiveMode]
    public_https_available: bool


class AccountResponse(BaseModel):
    id: str
    name: str
    username: str | None


class UsageResponse(BaseModel):
    kind: Literal["deployment", "workflow"]
    id: UUID
    name: str


class ConnectionResponse(BaseModel):
    id: UUID
    channel: str
    name: str
    account: AccountResponse
    status: Literal["working", "needs_attention"]
    last_error: str | None
    credentials: dict[str, str] = Field(description="Secret fields are masked. Send a masked value back to keep it.")
    used_by: list[UsageResponse]
    created_at: datetime
    updated_at: datetime


class ChatResponse(BaseModel):
    id: str
    title: str
    kind: Literal["private", "group", "channel"]
    username: str | None


class CreateConnectionBody(BaseModel):
    channel: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)
    credentials: dict[str, str]


class UpdateConnectionBody(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=MAX_NAME_LENGTH)
    credentials: dict[str, str] | None = Field(
        default=None, description="New credentials, checked with the platform before they are saved."
    )


def _channel(manifest: ChannelPluginManifest, *, public_https: bool) -> ChannelResponse:
    return ChannelResponse(
        name=manifest.name,
        label=manifest.label,
        description=manifest.description,
        credential_schema=[field_response(f) for f in manifest.credential_schema],
        max_message_length=manifest.max_message_length,
        buttons=manifest.buttons,
        receive_modes=list(manifest.receive_modes),
        public_https_available=public_https,
    )


def _connection(view: ConnectionView) -> ConnectionResponse:
    record = view.record
    return ConnectionResponse(
        id=record.id,
        channel=record.channel,
        name=record.name,
        account=AccountResponse(id=record.account.id, name=record.account.name, username=record.account.username),
        status=record.status.value,
        last_error=record.last_error,
        credentials=dict(view.credentials),
        used_by=[UsageResponse(kind=u.kind, id=u.id, name=u.name) for u in view.used_by],
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


@router.get("/channels", response_model=list[ChannelResponse])
def list_channels(_: AdminDep, services: ServicesDep) -> list[ChannelResponse]:
    public_https = services.channel_lifecycle.https_public_url is not None
    return [_channel(manifest, public_https=public_https) for manifest in services.connections.channels()]


@router.get("/connections", response_model=list[ConnectionResponse])
def list_connections(caller: AdminDep, services: ServicesDep) -> list[ConnectionResponse]:
    return [_connection(view) for view in services.connections.all(caller)]


@router.post("/connections", response_model=ConnectionResponse, status_code=status.HTTP_201_CREATED)
def create_connection(body: CreateConnectionBody, caller: AdminDep, services: ServicesDep) -> ConnectionResponse:
    """Checks the credentials with the platform (Telegram: `getMe`) before saving."""
    return _connection(services.connections.create(caller, body.channel, body.name, body.credentials))


@router.get("/connections/{connection_id}", response_model=ConnectionResponse)
def get_connection(connection_id: UUID, caller: AdminDep, services: ServicesDep) -> ConnectionResponse:
    return _connection(services.connections.get(caller, ConnectionId(connection_id)))


@router.patch("/connections/{connection_id}", response_model=ConnectionResponse)
def update_connection(
    connection_id: UUID, body: UpdateConnectionBody, caller: AdminDep, services: ServicesDep
) -> ConnectionResponse:
    return _connection(services.connections.update(caller, ConnectionId(connection_id), body.name, body.credentials))


@router.post("/connections/{connection_id}/check", response_model=ConnectionResponse)
def recheck_connection(connection_id: UUID, caller: AdminDep, services: ServicesDep) -> ConnectionResponse:
    """Checks the saved credentials again; a refusal marks the connection as needing attention."""
    return _connection(services.connections.check(caller, ConnectionId(connection_id)))


@router.delete("/connections/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_connection(connection_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    services.connections.delete(caller, ConnectionId(connection_id))


@router.get("/connections/{connection_id}/chats", response_model=list[ChatResponse])
def list_recent_chats(connection_id: UUID, caller: AdminDep, services: ServicesDep) -> list[ChatResponse]:
    """Chats the bot has seen lately, to choose where a workflow sends. Asks the platform each time."""
    chats = services.connections.recent_chats(caller, ConnectionId(connection_id))
    return [ChatResponse(id=c.id, title=c.title, kind=c.kind, username=c.username) for c in chats]
