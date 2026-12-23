"""Provider endpoints end to end, against real PostgreSQL and Redis. No call leaves the machine."""

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "Owner-password1"}
API_KEY = "sk-test-0123456789abcdef"


def signed_in(client: TestClient) -> dict[str, str]:
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def test_lists_builtin_providers_with_schemas(client: TestClient) -> None:
    signed_in(client)

    providers = {p["name"]: p for p in client.get("/console/api/providers").json()}

    assert set(providers) == {"openai", "openrouter", "anthropic"}
    assert providers["openai"]["configured"] is False
    assert providers["openai"]["credential_schema"][0]["type"] == "secret"


def test_credentials_are_stored_encrypted_and_shown_masked(client: TestClient, migrated_engine: Engine) -> None:
    csrf = signed_in(client)

    saved = client.put("/console/api/providers/openai/credentials", json={"values": {"api_key": API_KEY}}, headers=csrf)

    assert saved.status_code == 200
    assert saved.json()["values"]["api_key"] != API_KEY
    with migrated_engine.connect() as conn:
        stored = conn.execute(text("SELECT encrypted_values FROM provider_credentials")).scalar_one()
    assert API_KEY not in stored
    assert stored.startswith("v1:")
    assert client.get("/console/api/providers/openai/credentials").json() == saved.json()
    listed = {p["name"]: p["configured"] for p in client.get("/console/api/providers").json()}
    assert listed["openai"] is True


def test_invalid_input_unknown_provider_and_delete(client: TestClient) -> None:
    csrf = signed_in(client)

    invalid = client.put("/console/api/providers/openai/credentials", json={"values": {}}, headers=csrf)
    assert (invalid.status_code, invalid.json()["code"]) == (422, "invalid_credentials_input")
    unknown = client.put("/console/api/providers/nope/credentials", json={"values": {}}, headers=csrf)
    assert (unknown.status_code, unknown.json()["code"]) == (404, "unknown_provider")

    client.put("/console/api/providers/openai/credentials", json={"values": {"api_key": API_KEY}}, headers=csrf)
    assert client.delete("/console/api/providers/openai/credentials", headers=csrf).status_code == 204
    assert client.get("/console/api/providers/openai/credentials").json()["code"] == "credentials_not_configured"


def test_connection_check_refuses_a_base_url_on_an_internal_address(client: TestClient) -> None:
    csrf = signed_in(client)
    values = {"api_key": API_KEY, "base_url": "http://169.254.169.254/v1"}

    result = client.post("/console/api/providers/openai/check", json={"model": "m", "values": values}, headers=csrf)

    assert result.status_code == 200
    assert result.json() == {
        "ok": False,
        "error_kind": "blocked_address",
        "message": "This address is not allowed: it points to a private or internal network.",
    }


def test_provider_endpoints_need_a_session(client: TestClient) -> None:
    assert client.get("/console/api/providers").status_code == 401


def test_an_admin_enters_the_context_window_of_a_model(client: TestClient) -> None:
    """Spec P4-15: an entered window wins, and removing it goes back to the detected one."""
    csrf = signed_in(client)
    path = "/console/api/providers/openai/context-window"
    model = "gpt-4o-mini"

    assert client.get(path, params={"model": model}).json() == {"entered": None, "detected": 128_000, "used": 128_000}
    for tokens in (16_000, 8_000):
        saved = client.put(path, json={"model": model, "tokens": tokens}, headers=csrf)
        assert saved.json() == {"entered": tokens, "detected": 128_000, "used": tokens}
    assert client.get(path, params={"model": "my-own"}).json() == {"entered": None, "detected": None, "used": 32_768}
    assert client.put(path, json={"model": model, "tokens": None}, headers=csrf).json()["used"] == 128_000
    assert client.put(path, json={"model": model, "tokens": 10}, headers=csrf).status_code == 422
    unknown = client.get("/console/api/providers/nope/context-window", params={"model": "m"})
    assert (unknown.status_code, unknown.json()["code"]) == (404, "unknown_provider")
