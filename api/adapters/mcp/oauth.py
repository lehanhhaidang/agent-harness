"""`McpOAuthGateway`: OAuth 2.1 requests for MCP servers (spec P3-03, items 8-11).

Discovery order, issuer comparison, and the metadata models come from the official MCP SDK. Every URL a
server names (metadata, registration, token) must be https, or in a network the operator allowed, and is
requested through the guarded client without following redirects.
"""

import base64
import json
import time
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import quote

import httpx
from mcp.client.auth.utils import (
    build_oauth_authorization_server_metadata_discovery_urls,
    build_protected_resource_metadata_discovery_urls,
    extract_resource_metadata_from_www_auth,
    extract_scope_from_www_auth,
    get_client_metadata_scopes,
    issuers_match,
)
from mcp.shared.auth import OAuthMetadata, OAuthToken, ProtectedResourceMetadata
from mcp.shared.auth_utils import check_resource_allowed, resource_url_from_server_url
from mcp.types import LATEST_PROTOCOL_VERSION
from pydantic import BaseModel, ValidationError

from libs.outbound_http import OutboundHttp, OutboundRefusedError
from providers.tool.base import Download, download
from services.mcp.contracts import (
    McpAuthorization,
    McpIssuerMismatchError,
    McpOAuth,
    McpOAuthDiscoveryError,
    McpOAuthError,
    McpTokens,
)
from services.tools.custom_contracts import AddressChecker, ToolUrlBlockedError

MAX_ANSWER_BYTES = 256 * 1024
REQUEST_TIMEOUT_SECONDS = 20
CLIENT_NAME = "Agent Harness"
PROBE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": LATEST_PROTOCOL_VERSION,
        "capabilities": {},
        "clientInfo": {"name": "agent-harness", "version": "0.1"},
    },
}


class _Registered(BaseModel):
    client_id: str
    client_secret: str = ""
    token_endpoint_auth_method: str = ""


class HttpMcpOAuthGateway:
    def __init__(self, outbound: OutboundHttp, addresses: AddressChecker, now: Callable[[], float] = time.time) -> None:
        self._outbound = outbound
        self._addresses = addresses
        self._now = now

    def discover(self, url: str, timeout_seconds: int) -> McpAuthorization:
        """Raises `McpOAuthDiscoveryError` or `McpIssuerMismatchError`."""
        headers = {"Accept": "application/json, text/event-stream"}
        probe = self._send("POST", url, timeout_seconds, json=PROBE, headers=headers).response
        resource, raw_resource = self._resource_metadata(probe, url, timeout_seconds)
        if not check_resource_allowed(resource_url_from_server_url(url), str(resource.resource)):
            raise McpOAuthDiscoveryError("The server's metadata describes another resource.")
        issuer = str(raw_resource["authorization_servers"][0])
        metadata, raw = self._server_metadata(issuer, url, timeout_seconds)
        for endpoint in (metadata.token_endpoint, metadata.authorization_endpoint, metadata.registration_endpoint):
            if endpoint is not None:
                self._check(str(endpoint))
        return McpAuthorization(
            issuer=str(raw["issuer"]),
            authorization_endpoint=str(metadata.authorization_endpoint),
            token_endpoint=str(metadata.token_endpoint),
            registration_endpoint=str(metadata.registration_endpoint) if metadata.registration_endpoint else None,
            token_auth_methods=tuple(metadata.token_endpoint_auth_methods_supported or ()),
            resource=str(raw_resource["resource"]),
            scope=get_client_metadata_scopes(extract_scope_from_www_auth(probe), resource) or "",
            supports_client_metadata=metadata.client_id_metadata_document_supported is True,
            sends_issuer=raw.get("authorization_response_iss_parameter_supported") is True,
            supports_pkce="S256" in (metadata.code_challenge_methods_supported or ()),
        )

    def register(self, found: McpAuthorization, redirect_uri: str) -> McpOAuth:
        methods = found.token_auth_methods
        body = {
            "client_name": CLIENT_NAME,
            "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none" if not methods or "none" in methods else methods[0],
        }
        if found.scope:
            body["scope"] = found.scope
        answer = self._send("POST", found.registration_endpoint or "", REQUEST_TIMEOUT_SECONDS, json=body)
        if answer.response.status_code not in (200, 201):
            raise McpOAuthError(f"The client could not be registered: {_reason(answer)}")
        try:
            client = _Registered.model_validate({k: v for k, v in _json(answer).items() if v is not None})
        except ValidationError as error:
            raise McpOAuthError("The client registration answer is not valid.") from error
        method = client.token_endpoint_auth_method or ("client_secret_basic" if client.client_secret else "none")
        return McpOAuth(client_id=client.client_id, client_secret=client.client_secret, token_auth_method=method)

    def exchange_code(self, oauth: McpOAuth, code: str, verifier: str, redirect_uri: str) -> McpTokens:
        return self._token(
            oauth,
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "code_verifier": verifier,
            },
        )

    def refresh(self, oauth: McpOAuth) -> McpTokens:
        return self._token(oauth, {"grant_type": "refresh_token", "refresh_token": oauth.refresh_token})

    def client_credentials(self, oauth: McpOAuth) -> McpTokens:
        body = {"grant_type": "client_credentials"}
        if oauth.scope:
            body["scope"] = oauth.scope
        return self._token(oauth, body)

    # ---------- helpers ----------

    def _resource_metadata(
        self, probe: httpx.Response, url: str, timeout: int
    ) -> tuple[ProtectedResourceMetadata, dict[str, Any]]:
        named = extract_resource_metadata_from_www_auth(probe)
        for candidate in build_protected_resource_metadata_discovery_urls(named, url):
            answer = self._send("GET", candidate, timeout)
            if answer.response.status_code != 200:
                continue
            try:
                raw = _json(answer)
                return ProtectedResourceMetadata.model_validate(raw), raw
            except (ValidationError, McpOAuthError):
                continue
        raise McpOAuthDiscoveryError

    def _server_metadata(self, issuer: str, url: str, timeout: int) -> tuple[OAuthMetadata, dict[str, Any]]:
        for candidate in build_oauth_authorization_server_metadata_discovery_urls(issuer, url):
            answer = self._send("GET", candidate, timeout)
            if answer.response.status_code != 200:
                continue
            try:
                raw = _json(answer)
                metadata = OAuthMetadata.model_validate(raw)
            except (ValidationError, McpOAuthError):
                continue
            if not issuers_match(str(raw["issuer"]), issuer):
                raise McpIssuerMismatchError("The authorization server's metadata names another issuer.")
            return metadata, raw
        raise McpOAuthDiscoveryError("The authorization server does not publish its metadata.")

    def _token(self, oauth: McpOAuth, form: dict[str, str]) -> McpTokens:
        form = {**form, "resource": oauth.resource}
        headers = {"Accept": "application/json"}
        if oauth.token_auth_method == "client_secret_basic":
            pair = f"{quote(oauth.client_id, safe='')}:{quote(oauth.client_secret, safe='')}"
            headers["Authorization"] = f"Basic {base64.b64encode(pair.encode()).decode()}"
        else:
            form["client_id"] = oauth.client_id
            if oauth.token_auth_method == "client_secret_post":
                form["client_secret"] = oauth.client_secret
        answer = self._send("POST", oauth.token_endpoint, REQUEST_TIMEOUT_SECONDS, data=form, headers=headers)
        if answer.response.status_code != 200:
            raise McpOAuthError(f"The authorization server refused the token request: {_reason(answer)}")
        try:
            token = OAuthToken.model_validate(_json(answer))
        except ValidationError as error:
            raise McpOAuthError("The token answer is not valid.") from error
        return McpTokens(
            access_token=token.access_token,
            refresh_token=token.refresh_token or "",
            expires_at=None if token.expires_in is None else self._now() + token.expires_in,
            scope=token.scope or "",
        )

    def _check(self, url: str) -> None:
        try:
            self._addresses.check(url)
        except ToolUrlBlockedError as error:
            raise McpOAuthDiscoveryError(f"The server names an address that is not allowed. {error.message}") from error

    def _send(self, method: str, url: str, timeout: int, **body: Any) -> Download:
        self._check(url)
        try:
            with self._outbound.client() as client:
                client.follow_redirects = False
                client.timeout = httpx.Timeout(timeout, connect=5.0)
                return download(client, client.build_request(method, url, **body), MAX_ANSWER_BYTES)
        except OutboundRefusedError as error:
            raise McpOAuthDiscoveryError("The server names an address that is not allowed.") from error
        except httpx.HTTPError as error:
            raise McpOAuthError("The server or its authorization server could not be reached.") from error


def _json(answer: Download) -> dict[str, Any]:
    try:
        data = json.loads(answer.body)
    except ValueError as error:
        raise McpOAuthError("The authorization server's answer is not JSON.") from error
    if not isinstance(data, dict):
        raise McpOAuthError("The authorization server's answer is not a JSON object.")
    return data


def _reason(answer: Download) -> str:
    """The standard error fields only: an answer may otherwise echo what was sent."""
    try:
        data: Mapping[str, Any] = _json(answer)
    except McpOAuthError:
        data = {}
    text = data.get("error_description") or data.get("error") or f"status {answer.response.status_code}"
    return str(text)[:300]
