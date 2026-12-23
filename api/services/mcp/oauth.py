"""Signing in to an MCP server with OAuth 2.1 (spec P3-03, items 8 and 9).

Invariants:
- A sign-in belongs to the admin who started it, works once, and expires within minutes; the client chosen
  for it waits encrypted until the callback.
- The callback must come from the authorization server the sign-in started with (RFC 9207).
- Redirect and client metadata URLs come only from the operator's `PUBLIC_URL`, never from a request header.
"""

import base64
import hashlib
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from enums.mcp import McpAuthKind, McpGrant, McpServerStatus, McpToolStatus
from libs.caller import AdminCaller
from services.mcp.connections import McpConnections, with_tokens
from services.mcp.contracts import (
    InvalidMcpServerError,
    McpAuthorization,
    McpClientIdNeededError,
    McpConnection,
    McpConnectionError,
    McpIssuerMismatchError,
    McpNeedsAuthError,
    McpOAuth,
    McpOAuthDiscoveryError,
    McpOAuthError,
    McpServerChange,
    McpServerId,
    McpServerNotFoundError,
    McpServerRecord,
    McpSignInExpiredError,
    PendingSignIn,
    PublicUrlNotSetError,
    SignInStore,
)
from services.mcp.service import secret_method, url_hash

CLIENT_NAME = "Agent Harness"
CALLBACK_PATH = "/console/api/mcp-servers/oauth/callback"
CLIENT_METADATA_PATH = "/console/api/mcp/oauth/client-metadata.json"


@dataclass(frozen=True, slots=True)
class SignInAnswer:
    """The query of the authorization server's redirect back to us. Untrusted."""

    state: str
    code: str = ""
    issuer: str | None = None
    error: str = ""
    error_description: str = ""


@dataclass(frozen=True, slots=True)
class McpOAuthService:
    connections: McpConnections
    sign_ins: SignInStore
    new_secret: Callable[[], str]
    """A random URL-safe string of at least 43 characters, as PKCE requires."""
    public_url: str | None = None

    def start(self, caller: AdminCaller, server_id: McpServerId) -> str:
        """Discover, choose a client, and return the authorization URL to open in the browser.

        Raises `McpServerNotFoundError`, `InvalidMcpServerError`, or an `McpOAuthError`.
        """
        if not self.public_url:
            raise PublicUrlNotSetError
        record = self.connections.store.get(caller.workspace_id, server_id)
        if record.auth is not McpAuthKind.OAUTH or record.grant is not McpGrant.AUTHORIZATION_CODE:
            raise InvalidMcpServerError("This server does not sign in with a browser.")
        stored = self.connections.of(record)
        found = self.connections.gateway.discover(stored.url, record.timeout_seconds)
        if not found.supports_pkce:
            raise McpOAuthDiscoveryError("The authorization server does not support PKCE with S256.")
        found = replace(found, scope=stored.oauth.wanted_scope or found.scope)
        client = self._client(stored.oauth, found)
        oauth = replace(
            McpOAuth(
                admin_client_id=stored.oauth.admin_client_id,
                admin_client_secret=stored.oauth.admin_client_secret,
                wanted_scope=stored.oauth.wanted_scope,
            ),
            client_id=client.client_id,
            client_secret=client.client_secret,
            token_auth_method=client.token_auth_method,
            issuer=found.issuer,
            token_endpoint=found.token_endpoint,
            resource=found.resource,
            scope=found.scope,
        )
        verifier, state = self.new_secret(), self.new_secret()
        sealed = self.connections.seal(caller.workspace_id, server_id, replace(stored, oauth=oauth))
        self.sign_ins.put(
            state,
            PendingSignIn(
                workspace_id=caller.workspace_id,
                server_id=server_id,
                account_id=caller.account_id,
                verifier=verifier,
                sends_issuer=found.sends_issuer,
                sealed_connection=sealed,
            ),
        )
        return _authorization_url(found, oauth, self._redirect_uri(), state, verifier)

    def finish(self, caller: AdminCaller, answer: SignInAnswer) -> McpServerId:
        """Exchange the code, store the tokens, and list the server's tools.

        Raises `McpSignInExpiredError`, `McpIssuerMismatchError`, or `McpOAuthError`.
        """
        pending = self.sign_ins.take(answer.state)
        if pending is None or (pending.account_id, pending.workspace_id) != (caller.account_id, caller.workspace_id):
            raise McpSignInExpiredError
        connection = self.connections.unseal(pending.workspace_id, pending.server_id, pending.sealed_connection)
        if answer.issuer is None:
            if pending.sends_issuer:
                raise McpIssuerMismatchError
        elif answer.issuer != connection.oauth.issuer:
            raise McpIssuerMismatchError
        if answer.error or not answer.code:
            raise McpOAuthError(f"The authorization server answered: {_shown(answer)}")
        record = self._unchanged(caller, pending.server_id, connection)
        tokens = self.connections.gateway.exchange_code(
            connection.oauth, answer.code, pending.verifier, self._redirect_uri()
        )
        connection = replace(connection, oauth=with_tokens(connection.oauth, tokens))
        reviewed = any(t.status is McpToolStatus.APPROVED for t in record.tools)
        change = McpServerChange(
            encrypted_connection=self.connections.seal(caller.workspace_id, record.id, connection),
            status=McpServerStatus.ACTIVE if reviewed else McpServerStatus.PENDING_REVIEW,
        )
        updated = self.connections.store.update(caller.workspace_id, record.id, change)
        try:
            with self.connections.session(updated) as session:
                definitions = session.list_tools()
        except (McpConnectionError, McpNeedsAuthError) as error:
            raise McpOAuthError("Signed in, but the server's tools could not be listed. Refresh the server.") from error
        self.connections.store.apply_listing(caller.workspace_id, record.id, definitions)
        return record.id

    @property
    def callback_url(self) -> str | None:
        """What an admin enters as the redirect URI of a client made by hand; None without `PUBLIC_URL`."""
        return self._redirect_uri() if self.public_url else None

    def client_metadata(self) -> dict[str, Any] | None:
        """The public Client ID Metadata Document, or None while `PUBLIC_URL` is not an HTTPS address."""
        url = self._client_metadata_url()
        if url is None:
            return None
        return {
            "client_id": url,
            "client_name": CLIENT_NAME,
            "redirect_uris": [self._redirect_uri()],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        }

    # ---------- helpers ----------

    def _client(self, stored: McpOAuth, found: McpAuthorization) -> McpOAuth:
        """In the MCP specification's order: entered by the admin, metadata document, dynamic registration."""
        if stored.admin_client_id:
            method = secret_method(found.token_auth_methods) if stored.admin_client_secret else "none"
            return McpOAuth(
                client_id=stored.admin_client_id, client_secret=stored.admin_client_secret, token_auth_method=method
            )
        metadata_url = self._client_metadata_url()
        if found.supports_client_metadata and metadata_url is not None:
            return McpOAuth(client_id=metadata_url, token_auth_method="none")
        if found.registration_endpoint:
            return self.connections.gateway.register(found, self._redirect_uri())
        raise McpClientIdNeededError

    def _unchanged(self, caller: AdminCaller, server_id: McpServerId, connection: McpConnection) -> McpServerRecord:
        """The server, if it still has the address the sign-in started with."""
        try:
            record = self.connections.store.get(caller.workspace_id, server_id)
        except McpServerNotFoundError as error:
            raise McpSignInExpiredError from error
        if url_hash(self.connections.of(record).url) != url_hash(connection.url):
            raise McpSignInExpiredError
        return record

    def _redirect_uri(self) -> str:
        return f"{(self.public_url or '').rstrip('/')}{CALLBACK_PATH}"

    def _client_metadata_url(self) -> str | None:
        if not self.public_url or not self.public_url.startswith("https://"):
            return None
        return f"{self.public_url.rstrip('/')}{CLIENT_METADATA_PATH}"


def _authorization_url(found: McpAuthorization, oauth: McpOAuth, redirect_uri: str, state: str, verifier: str) -> str:
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    query = {
        "response_type": "code",
        "client_id": oauth.client_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "resource": oauth.resource,
    }
    if oauth.scope:
        query["scope"] = oauth.scope
    if "offline_access" in oauth.scope.split():
        # OpenID Connect Core, section 11: without consent a repeated sign-in may bring no refresh token.
        query["prompt"] = "consent"
    parts = urlsplit(found.authorization_endpoint)
    return urlunsplit(parts._replace(query=urlencode([*parse_qsl(parts.query), *query.items()]), fragment=""))


def _shown(answer: SignInAnswer) -> str:
    return (answer.error_description or answer.error or "no code")[:300]
