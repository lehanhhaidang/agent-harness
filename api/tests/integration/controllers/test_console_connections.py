"""Connections end to end on PostgreSQL, with a fake platform (spec P4-08, part A)."""

from dataclasses import replace

from fastapi.testclient import TestClient

from extensions.application_services import ApplicationServices
from services.providers.credentials import mask_secret
from tests.fakes.channels import FakeChannelCatalog, FakeChannelPlugin

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "owner-password"}
MEMBER = {"email": "member@example.com", "name": "Member", "password": "member-password", "role": "member"}
GOOD = "good-shop-0123456789"
BASE = "/console/api/connections"


def signed_in(client: TestClient) -> dict[str, str]:
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def fake_platform(client: TestClient) -> None:
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    connections = replace(services.connections, catalog=FakeChannelCatalog(FakeChannelPlugin()))
    client.app.state.services = replace(services, connections=connections)  # pyrefly: ignore[missing-attribute]


def test_telegram_is_offered_with_its_token_form(client: TestClient) -> None:
    signed_in(client)

    [telegram] = client.get("/console/api/channels").json()

    assert (telegram["name"], telegram["max_message_length"], telegram["buttons"]) == ("telegram", 4096, True)
    assert [(f["name"], f["type"], f["required"]) for f in telegram["credential_schema"]] == [
        ("bot_token", "secret", True)
    ]


def test_add_rename_replace_check_and_delete(client: TestClient) -> None:
    csrf = signed_in(client)
    fake_platform(client)

    created = client.post(
        BASE, json={"channel": "fakechat", "name": "Shop bot", "credentials": {"token": GOOD}}, headers=csrf
    )
    assert created.status_code == 201, created.text
    connection = created.json()
    assert (connection["account"]["username"], connection["status"], connection["used_by"]) == (
        "shop_bot",
        "working",
        [],
    )
    assert connection["credentials"] == {"token": mask_secret(GOOD)}
    assert GOOD not in client.get(BASE).text

    path = f"{BASE}/{connection['id']}"
    refused = client.patch(path, json={"credentials": {"token": "bad"}}, headers=csrf)
    assert (refused.status_code, refused.json()["code"]) == (422, "connection_credentials_invalid")
    renamed = client.patch(path, json={"name": "Help bot", "credentials": connection["credentials"]}, headers=csrf)
    assert (renamed.status_code, renamed.json()["name"]) == (200, "Help bot")
    assert client.post(f"{path}/check", headers=csrf).json()["status"] == "working"

    assert client.delete(path, headers=csrf).status_code == 204
    assert client.get(BASE).json() == []


def test_refusals_have_their_codes(client: TestClient) -> None:
    csrf = signed_in(client)
    fake_platform(client)
    body = {"channel": "fakechat", "name": "Shop bot", "credentials": {"token": GOOD}}
    client.post(BASE, json=body, headers=csrf)

    cases = {
        "connection_exists": body | {"name": "Again"},
        "connection_name_taken": body | {"credentials": {"token": "good-news-0123456789"}},
        "connection_credentials_invalid": body | {"name": "Bad", "credentials": {"token": "bad"}},
        "channel_unreachable": body | {"name": "Down", "credentials": {"token": "down"}},
        "unknown_channel": body | {"channel": "pigeon"},
    }
    for code, request in cases.items():
        response = client.post(BASE, json=request, headers=csrf)
        assert response.json()["code"] == code, (code, response.text)
    missing = client.get(f"{BASE}/00000000-0000-0000-0000-000000000000")
    assert (missing.status_code, missing.json()["code"]) == (404, "connection_not_found")


def test_members_cannot_see_connections(client: TestClient) -> None:
    csrf = signed_in(client)
    client.post("/console/api/members", json=MEMBER, headers=csrf)
    client.cookies.clear()
    client.post("/console/api/login", json={"email": MEMBER["email"], "password": MEMBER["password"]})

    assert client.get(BASE).status_code == 403
