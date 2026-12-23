"""Records, ports, and errors of the MCP slice (spec P3-03).

Invariants:
- A tool reaches a run only when an admin approved it and the server's definition, read again at the
  start of that run, still hashes to the approved one.
- URLs, headers, OAuth clients, and tokens are stored encrypted, bound to the workspace and server, and
  only ever returned masked. A token is sent only to the server it was issued for.
"""

from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, NewType, Protocol
from uuid import UUID

from enums.mcp import McpAuthKind, McpFailure, McpGrant, McpServerStatus, McpToolStatus
from libs.caller import AccountId, WorkspaceId
from services.chat.contracts import ToolOutcome
from services.tools.contracts import ToolHints, ToolsError

McpServerId = NewType("McpServerId", UUID)

# ---------- stored records ----------


@dataclass(frozen=True, slots=True)
class McpOAuth:
    """Everything an `oauth` server needs, stored inside its encrypted connection. Empty means not known yet."""

    admin_client_id: str = ""
    """A client the admin registered by hand; used before any automatic registration."""
    admin_client_secret: str = ""
    client_id: str = ""
    client_secret: str = ""
    issuer: str = ""
    """The authorization server `client_id` and the tokens belong to."""
    token_endpoint: str = ""
    token_auth_method: str = ""
    resource: str = ""
    scope: str = ""
    wanted_scope: str = ""
    """Scopes to ask for at every sign-in: entered by the admin, plus any the server answered were missing.
    Empty asks for the ones the server suggests."""
    access_token: str = ""
    refresh_token: str = ""
    expires_at: float | None = None
    """Unix time; None when the authorization server gave no lifetime."""


@dataclass(frozen=True, slots=True)
class McpConnection:
    url: str
    headers: Mapping[str, str] = field(default_factory=dict)
    oauth: McpOAuth = field(default_factory=McpOAuth)


@dataclass(frozen=True, slots=True)
class McpToolRecord:
    name: str
    definition: Mapping[str, Any]
    """As last listed by the server: `name`, `title`, `description`, `inputSchema`, `outputSchema`, `annotations`."""
    definition_hash: str
    status: McpToolStatus
    approved_definition: Mapping[str, Any] | None = None
    """Kept next to `definition` so an admin can compare a changed tool."""
    approved_hash: str | None = None
    approved_by: AccountId | None = None
    approved_at: datetime | None = None

    @property
    def hints(self) -> ToolHints:
        """From the server's annotations: untrusted, they only seed suggested defaults."""
        annotations = self.definition.get("annotations") or {}
        return ToolHints(
            read_only=annotations.get("readOnlyHint") is True, destructive=annotations.get("destructiveHint") is True
        )


@dataclass(frozen=True, slots=True)
class McpServerRecord:
    id: McpServerId
    workspace_id: WorkspaceId
    name: str
    identifier: str
    auth: McpAuthKind
    grant: McpGrant
    timeout_seconds: int
    status: McpServerStatus
    failed_runs: int
    encrypted_connection: str
    tools: tuple[McpToolRecord, ...] = ()


@dataclass(frozen=True, slots=True)
class NewMcpServer:
    id: McpServerId
    name: str
    identifier: str
    url_hash: str
    encrypted_connection: str
    auth: McpAuthKind
    grant: McpGrant
    timeout_seconds: int
    status: McpServerStatus
    tools: tuple[McpToolRecord, ...] = ()


@dataclass(frozen=True, slots=True)
class McpServerChange:
    """New values of an edited server; None keeps the stored one."""

    name: str | None = None
    timeout_seconds: int | None = None
    encrypted_connection: str | None = None
    url_hash: str | None = None
    status: McpServerStatus | None = None
    forget_tools: bool = False
    """The URL changed, so it may be another server: every tool is dropped and reviewed again."""


@dataclass(frozen=True, slots=True)
class McpApproval:
    """The definition the admin looked at. Approving fails if the server changed it in the meantime."""

    name: str
    definition_hash: str


@dataclass(frozen=True, slots=True)
class McpLimits:
    max_servers: Callable[[], int] = lambda: 20
    max_tools: int = 100
    default_timeout_seconds: int = 30
    max_timeout_seconds: int = 300
    failed_runs_before_unreachable: int = 3


# ---------- talking to a server ----------


@dataclass(frozen=True, slots=True)
class McpTarget:
    url: str
    headers: Mapping[str, str]
    """Admin headers, or `Authorization` for an `oauth` server."""
    timeout_seconds: int
    max_tools: int


class McpSession(Protocol):
    """One initialized session. Usable from any thread until its context closes."""

    def list_tools(self) -> tuple[Mapping[str, Any], ...]:
        """Every tool's definition. Raises `McpConnectionError`."""
        ...

    def call(self, name: str, arguments: Mapping[str, Any]) -> ToolOutcome:
        """One `tools/call`. Never raises for expected failures: returns `tool_error`."""
        ...

    @property
    def missing_scope(self) -> str | None:
        """The scope of a 403 `insufficient_scope` challenge seen in this session; None when there was none."""
        ...


class McpConnector(Protocol):
    def open(self, target: McpTarget) -> AbstractContextManager[McpSession]:
        """Connect and `initialize` through the guarded client. Entering raises `McpConnectionError`."""
        ...


# ---------- OAuth ----------


@dataclass(frozen=True, slots=True)
class McpAuthorization:
    """What discovery found: the protected resource and its authorization server, with the issuer checked."""

    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    registration_endpoint: str | None
    token_auth_methods: tuple[str, ...]
    resource: str
    scope: str
    supports_client_metadata: bool
    """The server accepts a Client ID Metadata Document URL as `client_id`."""
    sends_issuer: bool
    """The server promises `iss` on the callback (RFC 9207), so a callback without it is refused."""
    supports_pkce: bool
    """The server advertises PKCE with S256; the MCP specification forbids a browser sign-in without it."""


@dataclass(frozen=True, slots=True)
class McpTokens:
    access_token: str
    refresh_token: str = ""
    expires_at: float | None = None
    scope: str = ""


@dataclass(frozen=True, slots=True)
class PendingSignIn:
    """An OAuth sign-in between the redirect and the callback; kept briefly and read once."""

    workspace_id: WorkspaceId
    server_id: McpServerId
    account_id: AccountId
    verifier: str
    sends_issuer: bool
    sealed_connection: str
    """The connection with the client chosen for this sign-in, encrypted. The server keeps its old client and
    tokens until the callback succeeds, so a run in between never sends them to a new authorization server."""


class McpOAuthGateway(Protocol):
    """OAuth requests, all through the guarded client. Every method raises `McpOAuthError`."""

    def discover(self, url: str, timeout_seconds: int) -> McpAuthorization: ...

    def register(self, found: McpAuthorization, redirect_uri: str) -> McpOAuth:
        """Dynamic Client Registration: a record with `client_id`, `client_secret`, and `token_auth_method`."""
        ...

    def exchange_code(self, oauth: McpOAuth, code: str, verifier: str, redirect_uri: str) -> McpTokens: ...

    def refresh(self, oauth: McpOAuth) -> McpTokens: ...

    def client_credentials(self, oauth: McpOAuth) -> McpTokens: ...


class SignInStore(Protocol):
    def put(self, state: str, sign_in: PendingSignIn) -> None: ...

    def take(self, state: str) -> PendingSignIn | None:
        """Read and delete, so a state works once. None when unknown or expired."""
        ...


class TokenLock(Protocol):
    def hold(self, server_id: McpServerId) -> AbstractContextManager[None]:
        """Waits for other holders of the same server, so only one run refreshes its token at a time."""
        ...


# ---------- persistence ----------


class McpServerStore(Protocol):
    """Every method is scoped to one workspace."""

    def list(self, workspace_id: WorkspaceId) -> list[McpServerRecord]: ...

    def get(self, workspace_id: WorkspaceId, server_id: McpServerId) -> McpServerRecord:
        """Raises `McpServerNotFoundError`."""
        ...

    def create(self, workspace_id: WorkspaceId, new: NewMcpServer, max_servers: int) -> McpServerRecord:
        """Raises `McpServerExistsError`, `McpServerLimitError`, or `ToolNameTakenError` (the identifier is taken
        by another server or an OpenAPI import)."""
        ...

    def update(self, workspace_id: WorkspaceId, server_id: McpServerId, change: McpServerChange) -> McpServerRecord:
        """Raises `McpServerNotFoundError` or `McpServerExistsError`."""
        ...

    def apply_listing(
        self, workspace_id: WorkspaceId, server_id: McpServerId, definitions: Sequence[Mapping[str, Any]]
    ) -> McpServerRecord:
        """Compare a `tools/list` with the stored tools and save the result, with the server's row locked."""
        ...

    def approve(
        self,
        workspace_id: WorkspaceId,
        server_id: McpServerId,
        approvals: Sequence[McpApproval],
        approved_by: AccountId,
    ) -> McpServerRecord:
        """Approve exactly these definitions and disable the rest. Raises `McpToolChangedError`."""
        ...

    def record_run(self, workspace_id: WorkspaceId, server_id: McpServerId, ok: bool, unreachable_after: int) -> None:
        """Count a run that could not use the server, or clear the count."""
        ...

    def delete(self, workspace_id: WorkspaceId, server_id: McpServerId) -> None: ...


# ---------- errors ----------


class McpConnectionError(Exception):
    """The server could not be used. `message` is safe to show to an admin."""

    def __init__(self, failure: McpFailure, message: str, scope: str | None = None) -> None:
        super().__init__(message)
        self.failure = failure
        self.message = message
        self.scope = scope


class McpOAuthError(ToolsError):
    message = "The sign-in with the server's authorization server failed."


class McpOAuthDiscoveryError(McpOAuthError):
    message = "The server does not publish usable OAuth metadata."


class McpIssuerMismatchError(McpOAuthError):
    message = "The answer came from another authorization server than the one the sign-in started with."


class McpClientIdNeededError(McpOAuthError):
    message = "The authorization server does not register clients by itself. Enter a client id for it."


class McpSignInExpiredError(McpOAuthError):
    message = "The sign-in expired, start again."


class PublicUrlNotSetError(McpOAuthError):
    message = "The operator must set PUBLIC_URL before servers can sign in with OAuth."


class McpNeedsAuthError(ToolsError):
    message = "An admin must sign in to this server first."


class McpServerNotFoundError(ToolsError):
    message = "This MCP server does not exist."


class McpServerExistsError(ToolsError):
    message = "This server is already added in the workspace."


class McpServerLimitError(ToolsError):
    message = "The workspace has reached its limit of MCP servers."


class McpHandshakeError(ToolsError):
    message = "The server did not answer as an MCP server."


class McpTooManyToolsError(ToolsError):
    message = "The server lists more tools than the limit."


class McpToolChangedError(ToolsError):
    message = "A tool changed or disappeared since it was shown. Review it again."


class InvalidMcpServerError(ToolsError):
    message = "The server's settings are not valid."
