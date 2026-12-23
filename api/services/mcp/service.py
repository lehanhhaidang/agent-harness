"""Admin use cases for MCP servers: add, review, refresh, edit, delete (spec P3-03, items 1-4 and 11)."""

import hashlib
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import UUID

from domain.tools.naming import RESERVED_IDENTIFIERS, identifier_from
from enums.audit import AuditAction, AuditActor
from enums.mcp import McpAuthKind, McpFailure, McpGrant, McpServerStatus
from libs.caller import AdminCaller
from services.audit.contracts import AuditLog, NewAuditEvent
from services.mcp.connections import McpConnections, with_tokens
from services.mcp.contracts import (
    InvalidMcpServerError,
    McpApproval,
    McpConnection,
    McpConnectionError,
    McpHandshakeError,
    McpOAuth,
    McpServerChange,
    McpServerId,
    McpServerRecord,
    McpTooManyToolsError,
    NewMcpServer,
)
from services.mcp.review import after_listing
from services.providers.credentials import mask_secret
from services.tools.contracts import ToolsError
from services.tools.custom_contracts import AddressChecker, ToolNameTakenError, ToolUrlBlockedError

HEADER_NAME = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]+$")
DEFAULT_PORTS = {"http": 80, "https": 443}


@dataclass(frozen=True, slots=True)
class AddMcpServer:
    name: str
    url: str
    auth: McpAuthKind = McpAuthKind.NONE
    headers: Mapping[str, str] = field(default_factory=dict)
    timeout_seconds: int | None = None
    """None takes the suggested default."""
    grant: McpGrant = McpGrant.AUTHORIZATION_CODE
    client_id: str = ""
    client_secret: str = ""
    scope: str = ""
    """Space separated; empty asks for the scopes the server suggests."""


@dataclass(frozen=True, slots=True)
class EditMcpServer:
    """None keeps the stored value. A header value sent back masked keeps the stored one."""

    name: str | None = None
    url: str | None = None
    headers: Mapping[str, str] | None = None
    timeout_seconds: int | None = None
    client_id: str | None = None
    client_secret: str | None = None
    scope: str | None = None
    """Asked for at the next sign-in."""


@dataclass(frozen=True, slots=True)
class McpServerView:
    """A server for the Admin UI; secrets are masked."""

    record: McpServerRecord
    url: str
    headers: Mapping[str, str]
    client_id: str
    """The client id the admin entered, if any."""
    scope: str
    """The scopes asked for at sign-in; empty means the ones the server suggests."""


@dataclass(frozen=True, slots=True)
class McpServerService:
    """Every admin (owner or admin) may manage servers.

    Invariants:
    - A server that does not answer as an MCP server is not saved.
    - New and changed tools are never offered until approved; editing the URL drops every approval and every
      stored secret, because the new address may be another server.
    """

    connections: McpConnections
    addresses: AddressChecker
    new_id: Callable[[], UUID]
    audit: AuditLog

    def list_servers(self, caller: AdminCaller) -> list[McpServerView]:
        return [self._view(r) for r in self.connections.store.list(caller.workspace_id)]

    def get(self, caller: AdminCaller, server_id: McpServerId) -> McpServerView:
        """Raises `McpServerNotFoundError`."""
        return self._view(self.connections.store.get(caller.workspace_id, server_id))

    def add(self, caller: AdminCaller, data: AddMcpServer) -> McpServerView:
        """Connect once, then store the server with every tool waiting for review.

        A server that signs in with a browser is stored as `needs_auth` without being contacted. Raises
        `InvalidMcpServerError`, `ToolUrlBlockedError`, `ToolNameTakenError`, `McpHandshakeError`,
        `McpTooManyToolsError`, `McpOAuthError`, `McpServerExistsError`, or `McpServerLimitError`.
        """
        timeout = self._timeout(data.timeout_seconds)
        identifier = identifier_from(data.name)
        if not data.name.strip():
            raise InvalidMcpServerError("The name is required.")
        if identifier in RESERVED_IDENTIFIERS:
            raise ToolNameTakenError(f"{identifier} is reserved; choose another name.")
        url = self._checked_url(data.url)
        connection = McpConnection(
            url=url,
            headers=_checked_headers(data.auth, data.headers),
            oauth=McpOAuth(
                admin_client_id=data.client_id.strip(),
                admin_client_secret=data.client_secret,
                wanted_scope=_scopes(data.scope),
            ),
        )
        status, definitions = McpServerStatus.NEEDS_AUTH, ()
        if data.auth is not McpAuthKind.OAUTH or data.grant is McpGrant.CLIENT_CREDENTIALS:
            if data.auth is McpAuthKind.OAUTH:
                connection = self._with_client_credentials(connection, timeout)
            definitions = self._listing(connection, timeout)
            status = McpServerStatus.PENDING_REVIEW
        server_id = McpServerId(self.new_id())
        new = NewMcpServer(
            id=server_id,
            name=data.name.strip(),
            identifier=identifier,
            url_hash=url_hash(url),
            encrypted_connection=self.connections.seal(caller.workspace_id, server_id, connection),
            auth=data.auth,
            grant=data.grant,
            timeout_seconds=timeout,
            status=status,
            tools=after_listing((), definitions),
        )
        limit = self.connections.limits.max_servers()
        return self._view(self.connections.store.create(caller.workspace_id, new, limit))

    def edit(self, caller: AdminCaller, server_id: McpServerId, data: EditMcpServer) -> McpServerView:
        """The identifier, and so every tool name, stays the same when the name changes.

        Raises `McpServerNotFoundError` and the errors of `add`.
        """
        record = self.connections.store.get(caller.workspace_id, server_id)
        if data.name is not None and not data.name.strip():
            raise InvalidMcpServerError("The name is required.")
        stored = self.connections.of(record)
        timeout = record.timeout_seconds if data.timeout_seconds is None else self._timeout(data.timeout_seconds)
        change = McpServerChange(name=data.name.strip() if data.name else None, timeout_seconds=timeout)
        url = stored.url if data.url is None else self._checked_url(data.url)
        moved = url_hash(url) != url_hash(stored.url)
        connection = self._edited(record, stored, data, url, moved)
        if not moved:
            sealed = self.connections.seal(caller.workspace_id, server_id, connection)
            change = replace(change, encrypted_connection=sealed)
            return self._view(self.connections.store.update(caller.workspace_id, server_id, change))
        status, definitions = McpServerStatus.NEEDS_AUTH, None
        if record.auth is not McpAuthKind.OAUTH or record.grant is McpGrant.CLIENT_CREDENTIALS:
            if record.auth is McpAuthKind.OAUTH:
                connection = self._with_client_credentials(connection, timeout)
            definitions = self._listing(connection, timeout)
            status = McpServerStatus.PENDING_REVIEW
        change = replace(
            change,
            encrypted_connection=self.connections.seal(caller.workspace_id, server_id, connection),
            url_hash=url_hash(url),
            status=status,
            forget_tools=True,
        )
        updated = self.connections.store.update(caller.workspace_id, server_id, change)
        if definitions is not None:
            updated = self.connections.store.apply_listing(caller.workspace_id, server_id, definitions)
        return self._view(updated)

    def refresh(self, caller: AdminCaller, server_id: McpServerId) -> McpServerView:
        """Read the server's tools again and compare them with the approved ones.

        Raises `McpServerNotFoundError`, `McpNeedsAuthError`, and the connection errors of `add`.
        """
        record = self.connections.store.get(caller.workspace_id, server_id)
        try:
            with self.connections.session(record) as session:
                definitions = session.list_tools()
        except McpConnectionError as error:
            raise admin_error(error) from error
        store, limits = self.connections.store, self.connections.limits
        store.record_run(caller.workspace_id, server_id, True, limits.failed_runs_before_unreachable)
        return self._view(store.apply_listing(caller.workspace_id, server_id, definitions))

    def approve(self, caller: AdminCaller, server_id: McpServerId, approvals: Sequence[McpApproval]) -> McpServerView:
        """Enable exactly these tools, pinned to the definitions the admin saw; the others become `disabled`.

        Raises `McpServerNotFoundError` or `McpToolChangedError`.
        """
        record = self.connections.store.approve(caller.workspace_id, server_id, approvals, caller.account_id)
        self.audit.record(
            NewAuditEvent(
                workspace_id=caller.workspace_id,
                actor=AuditActor.ACCOUNT,
                actor_id=str(caller.account_id),
                action=AuditAction.MCP_TOOLS_APPROVED,
                details={"server": record.identifier, "tools": {a.name: a.definition_hash for a in approvals}},
            )
        )
        return self._view(record)

    def delete(self, caller: AdminCaller, server_id: McpServerId) -> None:
        self.connections.store.delete(caller.workspace_id, server_id)

    # ---------- helpers ----------

    def _edited(
        self, record: McpServerRecord, stored: McpConnection, data: EditMcpServer, url: str, moved: bool
    ) -> McpConnection:
        headers = stored.headers
        if data.headers is not None:
            kept = {} if moved else stored.headers
            headers = _checked_headers(record.auth, _unmasked(data.headers, stored.headers, kept))
        elif moved and stored.headers:
            raise InvalidMcpServerError("Enter the headers again: stored values are not sent to a new address.")
        return McpConnection(url=url, headers=headers, oauth=_edited_client(record, stored.oauth, data, moved))

    def _with_client_credentials(self, connection: McpConnection, timeout: int) -> McpConnection:
        oauth = connection.oauth
        if not oauth.admin_client_id or not oauth.admin_client_secret:
            raise InvalidMcpServerError("Client credentials need a client id and a client secret.")
        found = self.connections.gateway.discover(connection.url, timeout)
        oauth = replace(
            oauth,
            client_id=oauth.admin_client_id,
            client_secret=oauth.admin_client_secret,
            issuer=found.issuer,
            token_endpoint=found.token_endpoint,
            token_auth_method=secret_method(found.token_auth_methods),
            resource=found.resource,
            scope=oauth.wanted_scope or found.scope,
        )
        tokens = self.connections.gateway.client_credentials(oauth)
        return replace(connection, oauth=with_tokens(oauth, tokens))

    def _listing(self, connection: McpConnection, timeout: int) -> tuple[Mapping[str, Any], ...]:
        try:
            with self.connections.connector.open(self.connections.target(connection, timeout)) as session:
                return session.list_tools()
        except McpConnectionError as error:
            raise admin_error(error) from error

    def _checked_url(self, url: str) -> str:
        normalized = normalized_url(url)
        self.addresses.check(normalized)
        return normalized

    def _timeout(self, seconds: int | None) -> int:
        limits = self.connections.limits
        if seconds is None:
            return limits.default_timeout_seconds
        if not 1 <= seconds <= limits.max_timeout_seconds:
            raise InvalidMcpServerError(f"The timeout must be between 1 and {limits.max_timeout_seconds} seconds.")
        return seconds

    def _view(self, record: McpServerRecord) -> McpServerView:
        connection = self.connections.of(record)
        return McpServerView(
            record=record,
            url=_masked_query(connection.url),
            headers={name: mask_secret(value) for name, value in connection.headers.items()},
            client_id=connection.oauth.admin_client_id,
            scope=connection.oauth.wanted_scope,
        )


def _edited_client(record: McpServerRecord, stored: McpOAuth, data: EditMcpServer, moved: bool) -> McpOAuth:
    """The OAuth part after an edit: a new address starts without any client, secret, or token of the old one."""
    secret = data.client_secret
    if secret and secret == mask_secret(stored.admin_client_secret):
        secret = None
    if moved:
        if secret is None and stored.admin_client_secret:
            raise InvalidMcpServerError("Enter the client secret again for the new address.")
        return McpOAuth(
            admin_client_id=(data.client_id or stored.admin_client_id).strip(),
            admin_client_secret=secret or "",
            wanted_scope=_scopes(data.scope or ""),
        )
    if data.scope is not None:
        stored = replace(stored, wanted_scope=_scopes(data.scope))
    if data.client_id is None and secret is None:
        return stored
    client_id = stored.admin_client_id if data.client_id is None else data.client_id.strip()
    entered = stored.admin_client_secret if secret is None else secret
    edited = replace(stored, admin_client_id=client_id, admin_client_secret=entered)
    if record.grant is McpGrant.CLIENT_CREDENTIALS:
        edited = replace(edited, client_id=client_id, client_secret=entered, access_token="", expires_at=None)
    return edited


def _scopes(text: str) -> str:
    return " ".join(text.split())


def admin_error(error: McpConnectionError) -> ToolsError:
    """A connection failure as the error an admin sees."""
    if error.failure is McpFailure.BLOCKED_ADDRESS:
        return ToolUrlBlockedError()
    if error.failure is McpFailure.TOO_MANY_TOOLS:
        return McpTooManyToolsError(error.message)
    return McpHandshakeError(f"{McpHandshakeError.message} {error.message}")


def normalized_url(url: str) -> str:
    """Lower-case scheme and host, no default port, no fragment. The path is kept as entered: some servers
    answer only with, or only without, a trailing slash."""
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError as error:
        raise InvalidMcpServerError("The URL is not valid.") from error
    scheme, host = parts.scheme.lower(), (parts.hostname or "").lower()
    if scheme not in DEFAULT_PORTS or not host or parts.username or parts.password:
        raise InvalidMcpServerError("The URL must be a full https URL without a user name or password.")
    netloc = f"[{host}]" if ":" in host else host
    if port is not None and port != DEFAULT_PORTS[scheme]:
        netloc = f"{netloc}:{port}"
    return urlunsplit((scheme, netloc, parts.path, parts.query, ""))


def url_hash(url: str) -> str:
    """Identifies a normalized URL; a trailing slash does not make it another server."""
    parts = urlsplit(url)
    same = urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), parts.query, ""))
    return hashlib.sha256(same.encode()).hexdigest()


def secret_method(supported: Sequence[str]) -> str:
    """How a client with a secret authenticates; RFC 8414 makes `client_secret_basic` the default."""
    if supported and "client_secret_basic" not in supported and "client_secret_post" in supported:
        return "client_secret_post"
    return "client_secret_basic"


def _checked_headers(auth: McpAuthKind, headers: Mapping[str, str]) -> dict[str, str]:
    if auth is not McpAuthKind.HEADERS:
        if headers:
            raise InvalidMcpServerError("Headers need the auth kind `headers`.")
        return {}
    checked = {name.strip(): value.strip() for name, value in headers.items()}
    if not checked:
        raise InvalidMcpServerError("Enter at least one header.")
    for name, value in checked.items():
        if not HEADER_NAME.match(name) or not value or "\n" in value or "\r" in value:
            raise InvalidMcpServerError(f"The header {name!r} is not valid.")
    return checked


def _unmasked(submitted: Mapping[str, str], stored: Mapping[str, str], kept: Mapping[str, str]) -> dict[str, str]:
    """`submitted` with masked values replaced by `kept` ones; a mask that cannot be kept is refused."""
    result: dict[str, str] = {}
    for name, value in submitted.items():
        if name in stored and value == mask_secret(stored[name]):
            if name not in kept:
                raise InvalidMcpServerError(f"Enter the header {name} again for the new address.")
            value = kept[name]
        result[name] = value
    return result


def _masked_query(url: str) -> str:
    parts = urlsplit(url)
    query = urlencode({key: "***" for key, _ in parse_qsl(parts.query, keep_blank_values=True)}, safe="*")
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))
