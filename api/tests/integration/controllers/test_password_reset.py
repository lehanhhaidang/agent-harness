import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from configs import HarnessSettings
from scripts.reset_password import reset_password
from services.accounts.contracts import MemberNotFoundError

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "Owner-password1"}
STAFF = {"email": "staff@example.com", "name": "Staff", "password": "Staff-password1", "role": "member"}
NEW = "Another-password2"


def log_in(client: TestClient, email: str, password: str) -> int:
    return client.post("/console/api/login", json={"email": email, "password": password}).status_code


def signed_in_owner(client: TestClient) -> dict[str, str]:
    client.post("/console/api/setup", json=OWNER)
    assert log_in(client, OWNER["email"], OWNER["password"]) == 200
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def test_owner_gives_a_member_a_new_password(client: TestClient) -> None:
    headers = signed_in_owner(client)
    account_id = client.post("/console/api/members", json=STAFF, headers=headers).json()["account_id"]
    url = f"/console/api/members/{account_id}/password"
    staff = TestClient(client.app)
    assert log_in(staff, STAFF["email"], STAFF["password"]) == 200

    assert client.post(url, json={"password": "too-weak"}, headers=headers).status_code == 422
    assert client.post(url, json={"password": NEW}, headers=headers).status_code == 204

    assert staff.get("/console/api/me").status_code == 401
    assert log_in(staff, STAFF["email"], STAFF["password"]) == 401
    assert log_in(staff, STAFF["email"], NEW) == 200


def test_the_server_command_lets_a_locked_out_owner_back_in(
    client: TestClient, integration_settings: HarnessSettings
) -> None:
    signed_in_owner(client)
    for _ in range(integration_settings.LOGIN_MAX_FAILURES):
        log_in(client, OWNER["email"], "wrong")
    assert log_in(client, OWNER["email"], OWNER["password"]) == 429

    with pytest.raises(ValidationError):
        reset_password(integration_settings, OWNER["email"], "too-weak")
    with pytest.raises(MemberNotFoundError):
        reset_password(integration_settings, "nobody@example.com", NEW)
    reset_password(integration_settings, OWNER["email"], NEW)

    assert log_in(client, OWNER["email"], NEW) == 200
