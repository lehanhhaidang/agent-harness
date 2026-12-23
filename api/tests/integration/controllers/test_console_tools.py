"""Tool plugin endpoints end to end (spec P3-02, items 4 and 5), against real PostgreSQL and Redis.

No call leaves the machine: connection checks only target internal addresses, which are refused.
"""

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "Owner-password1"}
API_KEY = "tvly-test-0123456789abcdef"


def signed_in(client: TestClient) -> dict[str, str]:
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def test_lists_native_tool_plugins_with_their_tools(client: TestClient) -> None:
    signed_in(client)

    plugins = {p["name"]: p for p in client.get("/console/api/tools").json()}

    assert set(plugins) == {
        "time",
        "web",
        "tavily",
        "brave_search",
        "searxng",
        "wikipedia",
        "knowledge",
        "code",
        "math",
        "ask",
        "email",
    }  # the admin tools stay with the Setup Agent (spec AC-00, item 17a)
    assert plugins["time"]["configured"] is True
    assert plugins["tavily"]["configured"] is False
    http_request = next(t for t in plugins["web"]["tools"] if t["name"] == "http_request")
    assert http_request["parameters"]["properties"]["url"]["type"] == "string"
    assert [f["name"] for f in http_request["settings_schema"]] == ["allowed_hosts", "headers"]
    assert http_request["hints"] == {"read_only": False, "destructive": True}


def test_tool_credentials_are_stored_encrypted_and_shown_masked(client: TestClient, migrated_engine: Engine) -> None:
    csrf = signed_in(client)

    saved = client.put("/console/api/tools/tavily/credentials", json={"values": {"api_key": API_KEY}}, headers=csrf)

    assert saved.status_code == 200
    assert saved.json()["plugin"] == "tavily"
    assert saved.json()["values"]["api_key"] != API_KEY
    with migrated_engine.connect() as conn:
        stored = conn.execute(text("SELECT encrypted_values FROM tool_credentials")).scalar_one()
    assert API_KEY not in stored
    assert stored.startswith("v1:")
    assert client.get("/console/api/tools/tavily/credentials").json() == saved.json()
    listed = {p["name"]: p["configured"] for p in client.get("/console/api/tools").json()}
    assert listed["tavily"] is True


def test_invalid_input_unknown_plugin_and_delete(client: TestClient) -> None:
    csrf = signed_in(client)

    invalid = client.put("/console/api/tools/tavily/credentials", json={"values": {}}, headers=csrf)
    assert (invalid.status_code, invalid.json()["code"]) == (422, "invalid_credentials_input")
    unknown = client.put("/console/api/tools/nope/credentials", json={"values": {}}, headers=csrf)
    assert (unknown.status_code, unknown.json()["code"]) == (404, "tool_plugin_not_found")

    client.put("/console/api/tools/tavily/credentials", json={"values": {"api_key": API_KEY}}, headers=csrf)
    assert client.delete("/console/api/tools/tavily/credentials", headers=csrf).status_code == 204
    assert client.get("/console/api/tools/tavily/credentials").json()["code"] == "credentials_not_configured"


def test_connection_checks_refuse_internal_addresses(client: TestClient) -> None:
    csrf = signed_in(client)
    searxng = {"base_url": "http://169.254.169.254"}
    smtp = {"host": "10.0.0.8", "port": "587", "security": "starttls", "from_address": "bot@example.com"}

    search = client.post("/console/api/tools/searxng/check", json={"values": searxng}, headers=csrf)
    email = client.post("/console/api/tools/email/check", json={"values": smtp}, headers=csrf)

    assert (search.status_code, search.json()["ok"], search.json()["error_kind"]) == (200, False, "blocked_address")
    assert (email.json()["ok"], email.json()["error_kind"]) == (False, "blocked_address")


def test_a_plugin_without_credentials_checks_ok(client: TestClient) -> None:
    csrf = signed_in(client)

    assert client.post("/console/api/tools/time/check", json={}, headers=csrf).json()["ok"] is True


def test_tool_endpoints_need_a_session(client: TestClient) -> None:
    assert client.get("/console/api/tools").status_code == 401
