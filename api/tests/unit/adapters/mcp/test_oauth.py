"""OAuth requests for MCP servers (spec P3-03, items 8-12), against scripted authorization servers."""

import base64
import json
from dataclasses import replace
from urllib.parse import parse_qs

import httpx
import pytest

from adapters.mcp.addresses import McpAddressChecker
from adapters.mcp.oauth import HttpMcpOAuthGateway
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.mcp.contracts import McpIssuerMismatchError, McpOAuth, McpOAuthDiscoveryError, McpOAuthError
from services.tools.custom_contracts import ToolUrlBlockedError
from tests.fakes.tools import AllowAll, MockOutbound

URL = "https://mcp.example.com/mcp"
ISSUER = "https://auth.example.com/tenant"
RESOURCE = {"resource": URL, "authorization_servers": [ISSUER], "scopes_supported": ["a", "b"]}
SERVER = {
    "issuer": ISSUER,
    "authorization_endpoint": f"{ISSUER}/authorize",
    "token_endpoint": f"{ISSUER}/token",
    "registration_endpoint": f"{ISSUER}/register",
    "code_challenge_methods_supported": ["S256"],
    "token_endpoint_auth_methods_supported": ["none"],
    "authorization_response_iss_parameter_supported": True,
}
CLIENT = McpOAuth(
    client_id="c 1",
    client_secret="s:1",
    token_endpoint=f"{ISSUER}/token",
    resource=URL,
    scope="a",
    token_auth_method="none",
    refresh_token="r1",
)


def site(pages: dict[str, object], challenge: str = "Bearer") -> MockOutbound:
    def answer(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == URL:
            return httpx.Response(401, headers={"www-authenticate": challenge})
        if url not in pages:
            return httpx.Response(404)
        page = pages[url]
        return page if isinstance(page, httpx.Response) else httpx.Response(200, json=page)

    return MockOutbound(answer)


def gateway(outbound: MockOutbound, *blocked: str) -> HttpMcpOAuthGateway:
    return HttpMcpOAuthGateway(outbound, AllowAll(*blocked), now=lambda: 1_000.0)


def well_known(**server: object) -> dict[str, object]:
    return {
        "https://mcp.example.com/.well-known/oauth-protected-resource/mcp": RESOURCE,
        "https://auth.example.com/.well-known/oauth-authorization-server/tenant": SERVER | server,
    }


def test_discovery_reads_the_resource_then_its_authorization_server() -> None:
    found = gateway(site(well_known())).discover(URL, 5)

    assert (found.issuer, found.resource, found.scope) == (ISSUER, URL, "a b")
    assert (found.token_endpoint, found.registration_endpoint) == (f"{ISSUER}/token", f"{ISSUER}/register")
    assert found.supports_pkce
    assert found.sends_issuer
    assert not found.supports_client_metadata


def test_discovery_prefers_the_challenges_metadata_url_and_scope() -> None:
    pages = well_known() | {"https://mcp.example.com/meta": RESOURCE}
    del pages["https://mcp.example.com/.well-known/oauth-protected-resource/mcp"]
    challenge = 'Bearer resource_metadata="https://mcp.example.com/meta", scope="only"'

    assert gateway(site(pages, challenge)).discover(URL, 5).scope == "only"


def test_discovery_falls_back_to_openid_configuration() -> None:
    pages = well_known()
    server = pages.pop("https://auth.example.com/.well-known/oauth-authorization-server/tenant")
    pages["https://auth.example.com/tenant/.well-known/openid-configuration"] = server

    assert gateway(site(pages)).discover(URL, 5).issuer == ISSUER


def test_discovery_refuses_missing_metadata_another_issuer_and_another_resource() -> None:
    other = well_known() | {
        "https://mcp.example.com/.well-known/oauth-protected-resource/mcp": RESOURCE
        | {"resource": "https://bank.example.com/"}
    }

    with pytest.raises(McpOAuthDiscoveryError):
        gateway(site({})).discover(URL, 5)
    with pytest.raises(McpIssuerMismatchError):
        gateway(site(well_known(issuer="https://evil.example.com"))).discover(URL, 5)
    with pytest.raises(McpOAuthDiscoveryError):
        gateway(site(other)).discover(URL, 5)


def test_discovery_never_requests_an_address_that_is_not_allowed() -> None:
    challenge = 'Bearer resource_metadata="http://169.254.169.254/latest"'
    outbound = site(well_known(), challenge)

    with pytest.raises(McpOAuthDiscoveryError):
        gateway(outbound, "169.254.169.254").discover(URL, 5)
    with pytest.raises(McpOAuthDiscoveryError):
        gateway(site(well_known(token_endpoint="http://10.0.0.1/token")), "10.0.0.1").discover(URL, 5)
    assert [str(r.url) for r in outbound.requests] == [URL]


def test_registration_sends_the_redirect_and_keeps_the_client() -> None:
    outbound = site(well_known() | {f"{ISSUER}/register": httpx.Response(201, json={"client_id": "new"})})
    found = gateway(outbound).discover(URL, 5)

    client = gateway(outbound).register(found, "https://dawkeep.example.com/cb")

    assert (client.client_id, client.client_secret, client.token_auth_method) == ("new", "", "none")
    sent = json.loads(outbound.requests[-1].content)
    assert sent["redirect_uris"] == ["https://dawkeep.example.com/cb"]
    assert sent["token_endpoint_auth_method"] == "none"


def form(outbound: MockOutbound) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(outbound.requests[-1].content.decode()).items()}


def test_the_code_is_exchanged_with_verifier_and_resource() -> None:
    answer = {"access_token": "t1", "token_type": "Bearer", "expires_in": 60, "refresh_token": "r2", "scope": "a"}
    outbound = site({f"{ISSUER}/token": answer})

    tokens = gateway(outbound).exchange_code(CLIENT, "code-1", "verifier-1", "https://dawkeep.example.com/cb")

    assert (tokens.access_token, tokens.refresh_token, tokens.expires_at) == ("t1", "r2", 1_060.0)
    assert form(outbound) == {
        "grant_type": "authorization_code",
        "code": "code-1",
        "redirect_uri": "https://dawkeep.example.com/cb",
        "code_verifier": "verifier-1",
        "resource": URL,
        "client_id": "c 1",
    }


def test_a_client_secret_goes_in_the_header_or_the_body_as_the_server_supports() -> None:
    answer = {"access_token": "t1", "token_type": "Bearer"}
    basic, post = site({f"{ISSUER}/token": answer}), site({f"{ISSUER}/token": answer})

    gateway(basic).client_credentials(replace(CLIENT, token_auth_method="client_secret_basic"))
    tokens = gateway(post).refresh(replace(CLIENT, token_auth_method="client_secret_post"))

    expected = base64.b64encode(b"c%201:s%3A1").decode()
    assert basic.requests[-1].headers["authorization"] == f"Basic {expected}"
    assert form(basic) == {"grant_type": "client_credentials", "scope": "a", "resource": URL}
    assert (form(post)["client_secret"], form(post)["refresh_token"]) == ("s:1", "r1")
    assert tokens.expires_at is None


def test_a_refused_token_request_shows_only_the_standard_error() -> None:
    body = {"error": "invalid_grant", "error_description": "expired", "echo": "s:1"}
    outbound = site({f"{ISSUER}/token": httpx.Response(400, json=body)})

    with pytest.raises(McpOAuthError) as caught:
        gateway(outbound).refresh(CLIENT)

    assert "expired" in caught.value.message
    assert "s:1" not in caught.value.message


def test_http_is_refused_except_in_a_network_the_operator_allowed() -> None:
    public = McpAddressChecker(GuardedOutboundHttp(OutboundPolicy()))
    trusted = McpAddressChecker(GuardedOutboundHttp(OutboundPolicy(allowed_networks=("10.1.0.0/16",))))

    trusted.check("http://10.1.2.3/mcp")
    public.check("https://93.184.215.14/mcp")
    for checker, url in (
        (public, "http://93.184.215.14/mcp"),
        (trusted, "http://93.184.215.14/mcp"),
        (public, "https://10.1.2.3/mcp"),
        (public, "ftp://93.184.215.14/"),
    ):
        with pytest.raises(ToolUrlBlockedError):
            checker.check(url)
