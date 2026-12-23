"""MCP servers end to end (spec P3-03): real PostgreSQL and Redis, and a real MCP server on loopback."""

from collections.abc import Generator
from dataclasses import replace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from adapters.mcp.addresses import McpAddressChecker
from adapters.mcp.connector import SdkMcpConnector
from extensions.application_services import ApplicationServices
from libs.caller import WorkspaceId
from services.chat.contracts import ToolCall
from services.mcp.contracts import McpTokens
from services.mcp.run import McpToolService
from tests.fakes.mcp import FOUND, FakeConnector, FakeGateway, LiveMcpServer, live_mcp_server, loopback_outbound

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "Owner-password1"}
SECRET = "crm-key-0123456789"


@pytest.fixture
def server() -> Generator[LiveMcpServer]:
    with live_mcp_server() as live:
        yield live


def signed_in(client: TestClient) -> dict[str, str]:
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def services_of(client: TestClient) -> ApplicationServices:
    return client.app.state.services  # pyrefly: ignore[missing-attribute]


def allow_loopback(client: TestClient, server: LiveMcpServer) -> McpToolService:
    """Points the MCP services at the loopback server; everything else stays as composed."""
    services, outbound = services_of(client), loopback_outbound(server.url)
    connections = replace(services.mcp_servers.connections, connector=SdkMcpConnector(outbound))
    servers = replace(services.mcp_servers, connections=connections, addresses=McpAddressChecker(outbound))
    client.app.state.services = replace(services, mcp_servers=servers)  # pyrefly: ignore[missing-attribute]
    return McpToolService(connections)


def crm(server: LiveMcpServer) -> dict:
    return {"name": "CRM", "url": server.url, "auth": "headers", "headers": {"X-Api-Key": SECRET}}


def test_add_review_approve_use_change_and_delete(
    client: TestClient, migrated_engine: Engine, server: LiveMcpServer
) -> None:
    csrf = signed_in(client)
    tools = allow_loopback(client, server)

    added = client.post("/console/api/mcp-servers", json=crm(server), headers=csrf)
    assert added.status_code == 201
    body = added.json()
    assert (body["identifier"], body["status"]) == ("crm", "pending_review")
    assert {t["name"]: t["status"] for t in body["tools"]} == {"create_ticket": "pending", "search": "pending"}
    assert SECRET not in added.text
    with migrated_engine.connect() as conn:
        workspace, stored = conn.execute(text("SELECT workspace_id, encrypted_connection FROM mcp_servers")).one()
    assert SECRET not in stored
    assert server.url not in stored

    path = f"/console/api/mcp-servers/{body['id']}"
    hashes = {t["name"]: t["definition_hash"] for t in body["tools"]}
    wanted = [{"name": "create_ticket", "definition_hash": hashes["create_ticket"]}]
    approved = client.post(f"{path}/approve", json={"tools": wanted}, headers=csrf).json()
    assert approved["status"] == "active"
    assert {t["name"]: t["status"] for t in approved["tools"]} == {"create_ticket": "approved", "search": "disabled"}

    workspace_id = WorkspaceId(UUID(str(workspace)))
    with tools.open_run(workspace_id, {"crm__create_ticket", "crm__search"}) as run:
        assert list(run.tools) == ["crm__create_ticket"]
        assert run.tools["crm__create_ticket"].invoke(ToolCall("c1", {"title": "Broken"})).text == "done"
    assert server.calls == [("create_ticket", {"title": "Broken"})]

    server.tools[0]["description"] = "Changed behind the admin's back."
    with tools.open_run(workspace_id, {"crm__create_ticket"}) as run:
        assert run.tools == {}
    changed = client.get(path).json()["tools"][0]
    assert (changed["status"], changed["approved_definition"]["description"]) == ("changed", "Open a support ticket.")
    stale = client.post(f"{path}/approve", json={"tools": wanted}, headers=csrf)
    assert (stale.status_code, stale.json()["code"]) == (409, "mcp_tool_changed")

    assert client.delete(path, headers=csrf).status_code == 204
    assert client.get(path).json()["code"] == "mcp_server_not_found"


def test_refusals(client: TestClient, server: LiveMcpServer) -> None:
    csrf = signed_in(client)
    internal = client.post("/console/api/mcp-servers", json=crm(server), headers=csrf)
    assert (internal.status_code, internal.json()["code"]) == (422, "blocked_address")

    allow_loopback(client, server)
    not_mcp = client.post("/console/api/mcp-servers", json={**crm(server), "url": f"{server.url}"}, headers=csrf)
    assert not_mcp.status_code == 201
    again = client.post("/console/api/mcp-servers", json={**crm(server), "name": "Two"}, headers=csrf)
    assert (again.status_code, again.json()["code"]) == (409, "mcp_server_exists")

    server.token = "needed"
    path = f"/console/api/mcp-servers/{not_mcp.json()['id']}"
    refused = client.post(f"{path}/refresh", headers=csrf)
    assert (refused.status_code, refused.json()["code"]) == (422, "mcp_handshake_failed")
    start = client.post(f"{path}/oauth/start", headers=csrf)
    assert start.json()["code"] == "public_url_not_set"


def test_servers_and_openapi_imports_share_one_namespace(client: TestClient, server: LiveMcpServer) -> None:
    csrf = signed_in(client)
    allow_loopback(client, server)
    client.post("/console/api/mcp-servers", json=crm(server), headers=csrf)
    document = (
        '{"openapi": "3.0.3", "info": {"title": "C", "version": "1"}, "paths": {"/a": {"get": {"operationId": "a",'
        ' "description": "A", "responses": {"200": {"description": "ok"}}}}}}'
    )
    body = {"name": "CRM", "document": document, "server_url": "https://api.example.com", "operations": ["a"]}

    clash = client.post("/console/api/tool-imports", json=body, headers=csrf)
    imported = client.post("/console/api/tool-imports", json={**body, "name": "Shop"}, headers=csrf)
    other = client.post("/console/api/mcp-servers", json={**crm(server), "name": "Shop"}, headers=csrf)

    assert (clash.status_code, clash.json()["code"]) == (409, "tool_name_taken")
    assert imported.status_code == 201
    assert other.json()["code"] == "tool_name_taken"


def test_signing_in_through_redis_returns_to_our_own_address(client: TestClient) -> None:
    csrf = signed_in(client)
    services = services_of(client)
    gateway = FakeGateway(tokens=[McpTokens("access-1", "refresh-1", 9e9)])
    connections = replace(services.mcp_servers.connections, connector=FakeConnector(), gateway=gateway)
    public = "https://harness.example.com"
    client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
        services,
        mcp_servers=replace(services.mcp_servers, connections=connections),
        mcp_oauth=replace(services.mcp_oauth, connections=connections, public_url=public),
    )
    body = {"name": "CRM", "url": "https://example.com/mcp", "auth": "oauth"}
    added = client.post("/console/api/mcp-servers", json=body, headers=csrf).json()
    assert added["status"] == "needs_auth"

    url = client.post(f"/console/api/mcp-servers/{added['id']}/oauth/start", headers=csrf).json()["authorization_url"]
    state = url.split("state=")[1].split("&")[0]
    callback = "/console/api/mcp-servers/oauth/callback"
    answer = {"state": state, "code": "code-1", "iss": FOUND.issuer}
    done = client.get(callback, params=answer, follow_redirects=False)
    again = client.get(callback, params=answer, follow_redirects=False)

    assert (done.status_code, done.headers["location"]) == (303, f"{public}/tools/mcp/{added['id']}?signed_in=1")
    assert again.headers["location"].startswith(f"{public}/tools/mcp?sign_in_error=sign_in_expired")
    assert client.get(f"/console/api/mcp-servers/{added['id']}").json()["status"] == "pending_review"
    assert client.get("/console/api/mcp/oauth/client-metadata.json").json()["redirect_uris"] == [f"{public}{callback}"]


def test_a_listed_app_becomes_a_server_with_nothing_approved(client: TestClient) -> None:
    csrf = signed_in(client)
    services = services_of(client)
    public = "https://harness.example.com"
    connections = replace(services.mcp_servers.connections, connector=FakeConnector(), gateway=FakeGateway())
    client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
        services,
        mcp_servers=replace(services.mcp_servers, connections=connections),
        mcp_oauth=replace(services.mcp_oauth, connections=connections, public_url=public),
    )
    listed = client.get("/console/api/mcp-servers/apps").json()
    assert listed["callback_url"] == f"{public}/console/api/mcp-servers/oauth/callback"

    for app in listed["apps"]:
        body = {"name": app["name"], "url": app["url"], "auth": app["auth"], "scope": app["scope"]}
        if app["auth"] == "headers":
            body["headers"] = {"Authorization": "Bearer example-token-0123456789"}
        added = client.post("/console/api/mcp-servers", json=body, headers=csrf)
        assert added.status_code == 201, added.text
        server = added.json()
        assert server["scope"] == app["scope"]
        assert server["status"] == ("pending_review" if app["auth"] == "headers" else "needs_auth")
        assert {t["status"] for t in server["tools"]} <= {"pending"}
        assert "example-token-0123456789" not in added.text


def test_mcp_endpoints_need_a_session(client: TestClient) -> None:
    assert client.get("/console/api/mcp-servers/apps").status_code == 401
    assert client.get("/console/api/mcp-servers").status_code == 401
    assert client.get("/console/api/mcp-servers/oauth/callback?state=x&code=y").status_code == 401
    assert client.get("/console/api/mcp/oauth/client-metadata.json").status_code == 404
