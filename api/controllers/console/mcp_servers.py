"""MCP servers: add, review, refresh, sign in, delete (spec P3-03)."""

from datetime import datetime
from typing import Annotated, Any
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from enums.mcp import McpAppId, McpAuthKind, McpGrant, McpServerStatus, McpToolStatus
from extensions.dependencies import ServicesDep
from services.mcp.apps import MCP_APPS
from services.mcp.contracts import (
    McpApproval,
    McpIssuerMismatchError,
    McpOAuthError,
    McpServerId,
    McpSignInExpiredError,
    McpToolRecord,
)
from services.mcp.oauth import CLIENT_METADATA_PATH, SignInAnswer
from services.mcp.service import AddMcpServer, EditMcpServer, McpServerView

router = APIRouter(prefix="/console/api/mcp-servers", tags=["mcp-servers"])
public_router = APIRouter(tags=["mcp-servers"])
ADMIN_PAGE = "/tools/mcp"
"""The Admin UI page the browser returns to after signing in (built in P3 step 9)."""

type HeaderMap = Annotated[dict[str, Annotated[str, Field(max_length=4000)]], Field(max_length=20)]


class AddMcpServerRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    url: str = Field(
        min_length=1, max_length=2000, description="https, or http only in a network the operator allowed."
    )
    auth: McpAuthKind = McpAuthKind.NONE
    headers: HeaderMap = Field(
        default_factory=dict, description="For `headers`: sent with every request; stored encrypted."
    )
    timeout_seconds: int | None = Field(default=None, ge=1, description="Per call; omit for the suggested default.")
    grant: McpGrant = Field(default=McpGrant.AUTHORIZATION_CODE, description="For `oauth`.")
    client_id: str = Field(default="", max_length=2000, description="For `oauth`: a client registered by hand.")
    client_secret: str = Field(default="", max_length=4000)
    scope: str = Field(
        default="",
        max_length=4000,
        description="For `oauth`: scopes, space separated; empty asks for the suggested ones.",
    )


class EditMcpServerRequest(BaseModel):
    """Only the sent fields change. Changing the URL drops the approvals, stored headers, and sign-in."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    url: str | None = Field(default=None, min_length=1, max_length=2000)
    headers: HeaderMap | None = Field(
        default=None, description="Replaces all headers; a masked value keeps the stored one."
    )
    timeout_seconds: int | None = Field(default=None, ge=1)
    client_id: str | None = Field(default=None, max_length=2000)
    client_secret: str | None = Field(default=None, max_length=4000)
    scope: str | None = Field(default=None, max_length=4000, description="Asked for at the next sign-in.")


class ApprovedToolRequest(BaseModel):
    name: str
    definition_hash: str = Field(description="The hash of the definition the admin reviewed.")


class ApproveMcpToolsRequest(BaseModel):
    tools: list[ApprovedToolRequest] = Field(description="Every tool to enable; the others become disabled.")


class McpHintsResponse(BaseModel):
    read_only: bool
    destructive: bool


class McpToolResponse(BaseModel):
    name: str
    status: McpToolStatus
    definition: dict[str, Any] = Field(description="As the server sends it now. Untrusted text.")
    definition_hash: str
    approved_definition: dict[str, Any] | None = Field(description="What was approved, to compare a changed tool.")
    approved_at: datetime | None
    approved_by: UUID | None
    hints: McpHintsResponse


class McpServerResponse(BaseModel):
    id: UUID
    name: str
    identifier: str
    url: str = Field(description="Query values are masked.")
    auth: McpAuthKind
    grant: McpGrant
    headers: dict[str, str] = Field(description="Masked.")
    client_id: str
    scope: str = Field(description="Scopes asked for at sign-in; empty means the ones the server suggests.")
    timeout_seconds: int
    status: McpServerStatus
    tools: list[McpToolResponse]


class McpAppResponse(BaseModel):
    id: McpAppId
    name: str
    url: str
    auth: McpAuthKind = Field(description="`headers`: a token sent as `Authorization: Bearer`.")
    needs_client: bool = Field(description="The admin must create an OAuth client at the vendor first.")
    scope: str
    docs_url: str


class McpAppsResponse(BaseModel):
    callback_url: str | None = Field(
        description="The redirect URI for a client made by hand; null while the operator has not set PUBLIC_URL."
    )
    apps: list[McpAppResponse]


class StartSignInResponse(BaseModel):
    authorization_url: str


def _tool(tool: McpToolRecord) -> McpToolResponse:
    return McpToolResponse(
        name=tool.name,
        status=tool.status,
        definition=dict(tool.definition),
        definition_hash=tool.definition_hash,
        approved_definition=dict(tool.approved_definition) if tool.approved_definition is not None else None,
        approved_at=tool.approved_at,
        approved_by=tool.approved_by,
        hints=McpHintsResponse(read_only=tool.hints.read_only, destructive=tool.hints.destructive),
    )


def _server(view: McpServerView) -> McpServerResponse:
    record = view.record
    return McpServerResponse(
        id=record.id,
        name=record.name,
        identifier=record.identifier,
        url=view.url,
        auth=record.auth,
        grant=record.grant,
        headers=dict(view.headers),
        client_id=view.client_id,
        scope=view.scope,
        timeout_seconds=record.timeout_seconds,
        status=record.status,
        tools=[_tool(t) for t in record.tools],
    )


@router.get("", response_model=list[McpServerResponse])
def list_mcp_servers(caller: AdminDep, services: ServicesDep) -> list[McpServerResponse]:
    return [_server(view) for view in services.mcp_servers.list_servers(caller)]


@router.post("", response_model=McpServerResponse, status_code=status.HTTP_201_CREATED)
def add_mcp_server(body: AddMcpServerRequest, caller: AdminDep, services: ServicesDep) -> McpServerResponse:
    """Connects once and lists the server's tools for review. No tool is usable until approved."""
    return _server(services.mcp_servers.add(caller, AddMcpServer(**body.model_dump())))


@router.get("/oauth/callback", response_class=RedirectResponse, status_code=status.HTTP_303_SEE_OTHER)
def finish_mcp_sign_in(  # noqa: PLR0913 - the parameters are the OAuth redirect's query
    caller: AdminDep,
    services: ServicesDep,
    state: str = "",
    code: str = "",
    iss: str | None = None,
    error: str = "",
    error_description: Annotated[str, Query(max_length=2000)] = "",
) -> RedirectResponse:
    """The authorization server sends the browser here; it continues to the server's page in the Admin UI."""
    answer = SignInAnswer(state=state, code=code, issuer=iss, error=error, error_description=error_description)
    try:
        server_id = services.mcp_oauth.finish(caller, answer)
    except McpOAuthError as failure:
        query = urlencode({"sign_in_error": _sign_in_code(failure), "message": failure.message})
        return _to_admin_page(services, f"{ADMIN_PAGE}?{query}")
    return _to_admin_page(services, f"{ADMIN_PAGE}/{server_id}?signed_in=1")


@router.get("/apps", response_model=McpAppsResponse)
def list_mcp_apps(_: AdminDep, services: ServicesDep) -> McpAppsResponse:
    """Well-known apps and how to add each as a server. Nothing is added or approved by listing them."""
    apps = [
        McpAppResponse(
            id=app.id,
            name=app.name,
            url=app.url,
            auth=app.auth,
            needs_client=app.needs_client,
            scope=app.scope,
            docs_url=app.docs_url,
        )
        for app in MCP_APPS
    ]
    return McpAppsResponse(callback_url=services.mcp_oauth.callback_url, apps=apps)


@router.get("/{server_id}", response_model=McpServerResponse)
def get_mcp_server(server_id: UUID, caller: AdminDep, services: ServicesDep) -> McpServerResponse:
    return _server(services.mcp_servers.get(caller, McpServerId(server_id)))


@router.patch("/{server_id}", response_model=McpServerResponse)
def edit_mcp_server(
    server_id: UUID, body: EditMcpServerRequest, caller: AdminDep, services: ServicesDep
) -> McpServerResponse:
    return _server(services.mcp_servers.edit(caller, McpServerId(server_id), EditMcpServer(**body.model_dump())))


@router.delete("/{server_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_mcp_server(server_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    services.mcp_servers.delete(caller, McpServerId(server_id))


@router.post("/{server_id}/approve", response_model=McpServerResponse)
def approve_mcp_tools(
    server_id: UUID, body: ApproveMcpToolsRequest, caller: AdminDep, services: ServicesDep
) -> McpServerResponse:
    approvals = [McpApproval(t.name, t.definition_hash) for t in body.tools]
    return _server(services.mcp_servers.approve(caller, McpServerId(server_id), approvals))


@router.post("/{server_id}/refresh", response_model=McpServerResponse)
def refresh_mcp_server(server_id: UUID, caller: AdminDep, services: ServicesDep) -> McpServerResponse:
    return _server(services.mcp_servers.refresh(caller, McpServerId(server_id)))


@router.post("/{server_id}/oauth/start", response_model=StartSignInResponse)
def start_mcp_sign_in(server_id: UUID, caller: AdminDep, services: ServicesDep) -> StartSignInResponse:
    return StartSignInResponse(authorization_url=services.mcp_oauth.start(caller, McpServerId(server_id)))


@public_router.get(CLIENT_METADATA_PATH, response_model=dict[str, Any])
def get_mcp_client_metadata(services: ServicesDep) -> dict[str, Any]:
    """The Client ID Metadata Document that authorization servers fetch. Public; it holds no secret."""
    document = services.mcp_oauth.client_metadata()
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return document


def _sign_in_code(error: McpOAuthError) -> str:
    if isinstance(error, McpSignInExpiredError):
        return "sign_in_expired"
    return "oauth_issuer_mismatch" if isinstance(error, McpIssuerMismatchError) else "oauth_failed"


def _to_admin_page(services: ServicesDep, path: str) -> RedirectResponse:
    """Always to our own address, whatever the query said."""
    return RedirectResponse(f"{services.mcp_oauth.public_url or ''}{path}", status.HTTP_303_SEE_OTHER)
