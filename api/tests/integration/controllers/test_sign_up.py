"""Self sign-up end to end (spec P6-02)."""

import pytest
from fastapi.testclient import TestClient

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "Owner-password1"}
VISITOR = {"workspace_name": "Mine", "email": "Visitor@example.com", "name": "Visitor", "password": "Visitor-password1"}
MAX_PER_HOUR = 3


@pytest.fixture
def open_client(client: TestClient) -> TestClient:
    """After setup, with sign-up switched on by the operator."""
    client.post("/console/api/setup", json=OWNER)
    set_sign_up(client, enabled=True)
    return client


def set_sign_up(client: TestClient, *, enabled: bool) -> None:
    sign_in(client)
    saved = client.put(
        "/console/api/system/sign-up",
        json={"enabled": enabled, "max_per_ip_per_hour": MAX_PER_HOUR},
        headers={"X-CSRF-Token": client.cookies["csrf_token"]},
    )
    assert saved.status_code == 200, saved.text


def sign_in(client: TestClient, person: dict[str, str] = OWNER) -> int:
    credentials = {"email": person["email"], "password": person["password"]}
    return client.post("/console/api/login", json=credentials).status_code


def test_sign_up_is_off_unless_the_operator_allows_it(client: TestClient) -> None:
    client.post("/console/api/setup", json=OWNER)

    refused = client.post("/console/api/sign-up", json=VISITOR)

    assert (refused.status_code, refused.json()["code"]) == (403, "sign_up_disabled")
    assert client.get("/console/api/setup").json()["sign_up_allowed"] is False


def test_the_first_person_must_use_the_setup_page(client: TestClient) -> None:
    assert client.get("/console/api/setup").json()["sign_up_allowed"] is False
    assert client.post("/console/api/sign-up", json=VISITOR).status_code == 403


def test_a_visitor_signs_up_and_owns_a_workspace_of_their_own(open_client: TestClient) -> None:
    assert open_client.get("/console/api/setup").json()["sign_up_allowed"] is True

    created = open_client.post("/console/api/sign-up", json=VISITOR)

    assert created.status_code == 201, created.text
    assert open_client.get("/console/api/me").json()["role"] == "owner"
    assert [m["email"] for m in open_client.get("/console/api/members").json()] == ["visitor@example.com"]
    assert open_client.get("/console/api/setup-agent").status_code == 200


def test_used_emails_and_too_many_sign_ups_are_refused(open_client: TestClient) -> None:

    answers = [
        open_client.post("/console/api/sign-up", json={**VISITOR, "email": OWNER["email"]}) for _ in range(MAX_PER_HOUR)
    ]
    limited = open_client.post("/console/api/sign-up", json=VISITOR)

    assert {(a.status_code, a.json()["code"]) for a in answers} == {(409, "email_taken")}
    assert (limited.status_code, limited.json()["code"]) == (429, "too_many_sign_ups")
    assert int(limited.headers["Retry-After"]) > 0
