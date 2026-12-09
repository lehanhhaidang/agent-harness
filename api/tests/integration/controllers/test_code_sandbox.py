"""The code sandbox endpoints on real PostgreSQL (spec P3-05, item 2). No call leaves the machine."""

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from tests.integration.controllers.test_mcp_servers import signed_in

KEY = "e2b_0123456789abcdef"
PATH = "/console/api/code-sandbox"


def test_choose_read_and_check_a_sandbox(client: TestClient, migrated_engine: Engine) -> None:
    csrf = signed_in(client)
    default = client.get(PATH).json()
    assert (default["provider"], default["internet_access"]) == ("monty", False)
    assert default["limits"] == {"timeout_seconds": 10, "memory_mb": 256, "output_chars": 20000}
    assert {p["name"]: p["configured"] for p in default["providers"]} == {"monty": True, "e2b": False}

    limits = {"timeout_seconds": 20, "memory_mb": 128, "output_chars": 5000}
    chosen = {"provider": "e2b", "limits": limits, "internet_access": True, "credentials": {"api_key": KEY}}
    missing = client.put(PATH, json={**chosen, "credentials": None}, headers=csrf)
    saved = client.put(PATH, json=chosen, headers=csrf)

    assert (missing.status_code, missing.json()["code"]) == (404, "credentials_not_configured")
    assert saved.status_code == 200
    assert KEY not in saved.text
    assert client.get(PATH).json() == saved.json()
    with migrated_engine.connect() as conn:
        plugin, stored = conn.execute(text("SELECT plugin, encrypted_values FROM tool_credentials")).one()
    assert plugin == "code_sandbox.e2b"
    assert KEY not in stored

    back = client.put(PATH, json={"provider": "monty", "limits": limits}, headers=csrf).json()
    assert (back["provider"], back["internet_access"]) == ("monty", False)
    above = {"provider": "monty", "limits": {**limits, "timeout_seconds": 26}}
    assert client.put(PATH, json=above, headers=csrf).json()["code"] == "invalid_sandbox_settings"
    check = client.post(f"{PATH}/check", json={"provider": "monty"}, headers=csrf).json()
    assert (check["ok"], check["error_kind"]) == (False, "unavailable")


def test_the_sandbox_endpoints_need_a_session(client: TestClient) -> None:
    assert client.get(PATH).status_code == 401
