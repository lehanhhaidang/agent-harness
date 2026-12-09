"""A real MCP server on loopback whose tools and behavior tests can change, and fakes of the MCP ports."""

import asyncio
import socket
import threading
import time
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field, replace
from typing import Any

import uvicorn
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.types import Receive, Scope, Send

from enums.mcp import McpServerStatus
from libs.caller import AccountId, WorkspaceId
from libs.clock import utcnow
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.chat.contracts import ToolOutcome
from services.mcp.contracts import (
    McpApproval,
    McpAuthorization,
    McpConnectionError,
    McpOAuth,
    McpOAuthError,
    McpServerChange,
    McpServerExistsError,
    McpServerId,
    McpServerNotFoundError,
    McpServerRecord,
    McpTarget,
    McpTokens,
    NewMcpServer,
    PendingSignIn,
)
from services.mcp.review import after_approval, after_listing

TICKET = {
    "name": "create_ticket",
    "description": "Open a support ticket.",
    "inputSchema": {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"]},
}
SEARCH = {
    "name": "search",
    "description": "Search tickets.",
    "inputSchema": {"type": "object", "properties": {"q": {"type": "string"}}},
    "annotations": {"readOnlyHint": True},
}


@dataclass
class LiveMcpServer:
    """State the running server reads on every request."""

    url: str = ""
    tools: list[dict[str, Any]] = field(default_factory=lambda: [dict(TICKET), dict(SEARCH)])
    token: str | None = None
    """When set, requests without this bearer token get a 401."""
    forbid_scope: str | None = None
    """When set, requests get a 403 asking for this scope."""
    headers: list[dict[str, str]] = field(default_factory=list)
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    list_requests: int = 0
    result: types.CallToolResult = field(
        default_factory=lambda: types.CallToolResult(content=[types.TextContent(type="text", text="done")])
    )


@contextmanager
def live_mcp_server() -> Generator[LiveMcpServer]:
    live = LiveMcpServer()
    server: Server = Server("tickets")

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        live.list_requests += 1
        return [types.Tool.model_validate(t) for t in live.tools]

    @server.call_tool(validate_input=False)
    async def call_tool(name: str, arguments: dict[str, Any]) -> types.CallToolResult:
        live.calls.append((name, arguments))
        return live.result

    manager = StreamableHTTPSessionManager(server, stateless=True)

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        headers = {k.decode(): v.decode() for k, v in scope["headers"]}
        live.headers.append(headers)
        refusal = None
        if live.token is not None and headers.get("authorization") != f"Bearer {live.token}":
            refusal = (401, b"Bearer")
        elif live.forbid_scope is not None:
            refusal = (403, f'Bearer error="insufficient_scope", scope="{live.forbid_scope}"'.encode())
        if refusal is not None:
            await send(
                {
                    "type": "http.response.start",
                    "status": refusal[0],
                    "headers": [(b"www-authenticate", refusal[1]), (b"content-length", b"0")],
                }
            )
            await send({"type": "http.response.body", "body": b""})
            return
        await manager.handle_request(scope, receive, send)

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    live.url = f"http://127.0.0.1:{port}/mcp"
    running = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="off"))

    async def serve() -> None:
        async with manager.run():
            await running.serve()

    thread = threading.Thread(target=lambda: asyncio.run(serve()), daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not running.started and time.monotonic() < deadline:
        time.sleep(0.02)
    try:
        yield live
    finally:
        running.should_exit = True
        thread.join(timeout=10)


def loopback_outbound(url: str) -> GuardedOutboundHttp:
    """The real guarded client, allowed to reach the loopback server's port only."""
    port = int(url.split(":")[2].split("/")[0])
    return GuardedOutboundHttp(OutboundPolicy(allowed_ports=frozenset({port}), allowed_networks=("127.0.0.0/8",)))


# ---------- fakes ----------


class InMemoryMcpServerStore:
    def __init__(self) -> None:
        self.rows: dict[McpServerId, McpServerRecord] = {}
        self.hashes: dict[McpServerId, str] = {}

    def list(self, workspace_id: WorkspaceId) -> list[McpServerRecord]:
        return [r for r in self.rows.values() if r.workspace_id == workspace_id]

    def get(self, workspace_id: WorkspaceId, server_id: McpServerId) -> McpServerRecord:
        row = self.rows.get(server_id)
        if row is None or row.workspace_id != workspace_id:
            raise McpServerNotFoundError
        return row

    def create(self, workspace_id: WorkspaceId, new: NewMcpServer, max_servers: int) -> McpServerRecord:
        if new.url_hash in self.hashes.values():
            raise McpServerExistsError
        self.hashes[new.id] = new.url_hash
        self.rows[new.id] = McpServerRecord(
            id=new.id,
            workspace_id=workspace_id,
            name=new.name,
            identifier=new.identifier,
            auth=new.auth,
            grant=new.grant,
            timeout_seconds=new.timeout_seconds,
            status=new.status,
            failed_runs=0,
            encrypted_connection=new.encrypted_connection,
            tools=new.tools,
        )
        return self.rows[new.id]

    def update(self, workspace_id: WorkspaceId, server_id: McpServerId, change: McpServerChange) -> McpServerRecord:
        row = self.get(workspace_id, server_id)
        names = ("name", "timeout_seconds", "encrypted_connection", "status")
        values = {n: getattr(change, n) for n in names if getattr(change, n) is not None}
        if change.url_hash:
            self.hashes[server_id] = change.url_hash
        if change.forget_tools:
            values["tools"] = ()
        self.rows[server_id] = replace(row, **values)
        return self.rows[server_id]

    def apply_listing(
        self, workspace_id: WorkspaceId, server_id: McpServerId, definitions: Sequence[Mapping[str, Any]]
    ) -> McpServerRecord:
        row = self.get(workspace_id, server_id)
        self.rows[server_id] = replace(row, tools=after_listing(row.tools, definitions))
        return self.rows[server_id]

    def approve(
        self,
        workspace_id: WorkspaceId,
        server_id: McpServerId,
        approvals: Sequence[McpApproval],
        approved_by: AccountId,
    ) -> McpServerRecord:
        row = self.get(workspace_id, server_id)
        tools = after_approval(row.tools, approvals, approved_by, utcnow())
        self.rows[server_id] = replace(row, tools=tools, status=McpServerStatus.ACTIVE)
        return self.rows[server_id]

    def record_run(self, workspace_id: WorkspaceId, server_id: McpServerId, ok: bool, unreachable_after: int) -> None:
        row = self.get(workspace_id, server_id)
        failed = 0 if ok else row.failed_runs + 1
        status = McpServerStatus.UNREACHABLE if failed >= unreachable_after else row.status
        if ok and row.status is McpServerStatus.UNREACHABLE:
            status = McpServerStatus.ACTIVE
        self.rows[server_id] = replace(row, failed_runs=failed, status=status)

    def delete(self, workspace_id: WorkspaceId, server_id: McpServerId) -> None:
        self.get(workspace_id, server_id)
        del self.rows[server_id]


@dataclass
class FakeSession:
    definitions: list[dict[str, Any]]
    missing_scope: str | None = None
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def list_tools(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(deepcopy(self.definitions))

    def call(self, name: str, arguments: Mapping[str, Any]) -> ToolOutcome:
        self.calls.append((name, dict(arguments)))
        return ToolOutcome.ok("done")


@dataclass
class FakeConnector:
    """`failures` are raised by the next opens, in order; then every open succeeds."""

    session: FakeSession = field(default_factory=lambda: FakeSession([dict(TICKET), dict(SEARCH)]))
    failures: list[McpConnectionError] = field(default_factory=list)
    targets: list[McpTarget] = field(default_factory=list)
    open_now: int = 0

    @contextmanager
    def open(self, target: McpTarget) -> Generator[FakeSession]:
        self.targets.append(target)
        if self.failures:
            raise self.failures.pop(0)
        self.open_now += 1
        try:
            yield self.session
        finally:
            self.open_now -= 1


FOUND = McpAuthorization(
    issuer="https://auth.example.com",
    authorization_endpoint="https://auth.example.com/authorize",
    token_endpoint="https://auth.example.com/token",
    registration_endpoint="https://auth.example.com/register",
    token_auth_methods=("none",),
    resource="https://mcp.example.com/mcp",
    scope="tickets:read",
    supports_client_metadata=False,
    sends_issuer=True,
    supports_pkce=True,
)


@dataclass
class FakeGateway:
    found: McpAuthorization = FOUND
    tokens: list[McpTokens] = field(default_factory=list)
    """Handed out in order; asking for more raises `McpOAuthError`."""
    requests: list[tuple[str, McpOAuth]] = field(default_factory=list)
    codes: list[tuple[str, str, str]] = field(default_factory=list)

    def discover(self, url: str, timeout_seconds: int) -> McpAuthorization:
        return self.found

    def register(self, found: McpAuthorization, redirect_uri: str) -> McpOAuth:
        return McpOAuth(client_id="registered", token_auth_method="none")

    def exchange_code(self, oauth: McpOAuth, code: str, verifier: str, redirect_uri: str) -> McpTokens:
        self.codes.append((code, verifier, redirect_uri))
        return self._next("exchange", oauth)

    def refresh(self, oauth: McpOAuth) -> McpTokens:
        return self._next("refresh", oauth)

    def client_credentials(self, oauth: McpOAuth) -> McpTokens:
        return self._next("client_credentials", oauth)

    def _next(self, kind: str, oauth: McpOAuth) -> McpTokens:
        self.requests.append((kind, oauth))
        if not self.tokens:
            raise McpOAuthError
        return self.tokens.pop(0)


class MemorySignIns:
    def __init__(self) -> None:
        self.waiting: dict[str, PendingSignIn] = {}

    def put(self, state: str, sign_in: PendingSignIn) -> None:
        self.waiting[state] = sign_in

    def take(self, state: str) -> PendingSignIn | None:
        return self.waiting.pop(state, None)


class NoLock:
    def __init__(self) -> None:
        self.held: list[McpServerId] = []

    @contextmanager
    def hold(self, server_id: McpServerId) -> Generator[None]:
        self.held.append(server_id)
        yield
