"""Opening sessions to stored servers: secrets, tokens, and what a failed sign-in does to a server."""

import json
from collections.abc import Callable, Generator
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass, replace
from typing import Any

from enums.mcp import McpAuthKind, McpFailure, McpGrant, McpServerStatus
from libs.caller import WorkspaceId
from services.mcp.contracts import (
    McpConnection,
    McpConnectionError,
    McpConnector,
    McpLimits,
    McpNeedsAuthError,
    McpOAuth,
    McpOAuthError,
    McpOAuthGateway,
    McpServerChange,
    McpServerId,
    McpServerRecord,
    McpServerStore,
    McpSession,
    McpTarget,
    McpTokens,
    TokenLock,
)
from services.providers.contracts import CredentialCipher

REFRESH_BEFORE_SECONDS = 60


@dataclass(frozen=True, slots=True)
class McpConnections:
    """Invariants: a token is refreshed by one run at a time, and one that cannot be renewed marks the server
    `needs_auth` without deleting what is stored."""

    store: McpServerStore
    connector: McpConnector
    gateway: McpOAuthGateway
    lock: TokenLock
    cipher: CredentialCipher
    now: Callable[[], float]
    """Unix time."""
    limits: McpLimits = McpLimits()

    def seal(self, workspace_id: WorkspaceId, server_id: McpServerId, connection: McpConnection) -> str:
        payload = {"url": connection.url, "headers": dict(connection.headers), "oauth": asdict(connection.oauth)}
        return self.cipher.encrypt(json.dumps(payload), _context(workspace_id, server_id))

    def unseal(self, workspace_id: WorkspaceId, server_id: McpServerId, sealed: str) -> McpConnection:
        data: dict[str, Any] = json.loads(self.cipher.decrypt(sealed, _context(workspace_id, server_id)))
        return McpConnection(url=data["url"], headers=data["headers"], oauth=McpOAuth(**data["oauth"]))

    def of(self, record: McpServerRecord) -> McpConnection:
        return self.unseal(record.workspace_id, record.id, record.encrypted_connection)

    def target(self, connection: McpConnection, timeout_seconds: int) -> McpTarget:
        token = connection.oauth.access_token
        headers = {"Authorization": f"Bearer {token}"} if token else dict(connection.headers)
        return McpTarget(connection.url, headers, timeout_seconds, self.limits.max_tools)

    @contextmanager
    def session(self, record: McpServerRecord) -> Generator[McpSession]:
        """One initialized session with a stored server, its token refreshed when needed.

        Raises `McpNeedsAuthError` when an admin has to sign in (the server is marked), or `McpConnectionError`.
        """
        with ExitStack() as stack:
            session = self._enter(stack, record)
            try:
                yield session
            finally:
                if session.missing_scope is not None and record.auth is McpAuthKind.OAUTH:
                    self._ask_for_scope(record, session.missing_scope)

    def _enter(self, stack: ExitStack, record: McpServerRecord) -> McpSession:
        oauth = record.auth is McpAuthKind.OAUTH
        connection = self._with_token(record) if oauth else self.of(record)
        try:
            return stack.enter_context(self.connector.open(self.target(connection, record.timeout_seconds)))
        except McpConnectionError as error:
            if oauth and error.failure is McpFailure.INSUFFICIENT_SCOPE:
                self._ask_for_scope(record, error.scope or "")
                raise McpNeedsAuthError from error
            if not oauth or error.failure is not McpFailure.UNAUTHORIZED:
                raise
        connection = self._with_token(record, refused=connection.oauth.access_token)
        try:
            return stack.enter_context(self.connector.open(self.target(connection, record.timeout_seconds)))
        except McpConnectionError as error:
            if error.failure is McpFailure.UNAUTHORIZED:
                self._needs_auth(record)
                raise McpNeedsAuthError from error
            raise

    def _with_token(self, record: McpServerRecord, refused: str | None = None) -> McpConnection:
        """The connection with a usable access token; `refused` is a token the server just rejected."""
        if record.status is McpServerStatus.NEEDS_AUTH and record.grant is McpGrant.AUTHORIZATION_CODE:
            raise McpNeedsAuthError
        connection = self.of(record)
        if self._usable(connection.oauth, refused):
            return connection
        with self.lock.hold(record.id):
            fresh = self.store.get(record.workspace_id, record.id)
            connection = self.of(fresh)
            if self._usable(connection.oauth, refused):
                return connection
            try:
                tokens = self._renewed(fresh, connection.oauth)
            except McpOAuthError as error:
                self._needs_auth(record)
                raise McpNeedsAuthError from error
            connection = replace(connection, oauth=with_tokens(connection.oauth, tokens))
            sealed = self.seal(record.workspace_id, record.id, connection)
            self.store.update(record.workspace_id, record.id, McpServerChange(encrypted_connection=sealed))
            return connection

    def _usable(self, oauth: McpOAuth, refused: str | None) -> bool:
        if not oauth.access_token or oauth.access_token == refused:
            return False
        return oauth.expires_at is None or oauth.expires_at > self.now() + REFRESH_BEFORE_SECONDS

    def _renewed(self, record: McpServerRecord, oauth: McpOAuth) -> McpTokens:
        if record.grant is McpGrant.CLIENT_CREDENTIALS:
            return self.gateway.client_credentials(oauth)
        if not oauth.refresh_token:
            raise McpOAuthError("There is no refresh token.")
        return self.gateway.refresh(oauth)

    def _needs_auth(self, record: McpServerRecord) -> None:
        change = McpServerChange(status=McpServerStatus.NEEDS_AUTH)
        self.store.update(record.workspace_id, record.id, change)

    def _ask_for_scope(self, record: McpServerRecord, scope: str) -> None:
        """Remember the union of scopes for the next connect. A run never opens a browser step."""
        connection = self.of(self.store.get(record.workspace_id, record.id))
        oauth = connection.oauth
        union = " ".join(sorted({*oauth.scope.split(), *oauth.wanted_scope.split(), *scope.split()}))
        connection = replace(connection, oauth=replace(oauth, wanted_scope=union))
        change = McpServerChange(
            encrypted_connection=self.seal(record.workspace_id, record.id, connection),
            status=McpServerStatus.NEEDS_AUTH,
        )
        self.store.update(record.workspace_id, record.id, change)


def with_tokens(oauth: McpOAuth, tokens: McpTokens) -> McpOAuth:
    """`oauth` with new tokens; a refresh that returns no refresh token or scope keeps the earlier ones."""
    return replace(
        oauth,
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token or oauth.refresh_token,
        expires_at=tokens.expires_at,
        scope=tokens.scope or oauth.scope,
    )


def _context(workspace_id: WorkspaceId, server_id: McpServerId) -> str:
    return f"mcp-connection:{workspace_id}:{server_id}"
