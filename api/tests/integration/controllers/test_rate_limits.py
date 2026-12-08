"""Rate limits over HTTP: console settings, chat 429s, and session starts per IP (spec P2-05)."""

from uuid import uuid4

from fastapi.testclient import TestClient

from extensions.application_services import ApplicationServices
from libs.caller import RoleId
from services.chat.contracts import NewRun
from services.chat.service import owner_of
from tests.integration.controllers.test_widget_chat import (
    HOST_ORIGIN,
    OWNER,
    ready_app,
    use_scripted_model,
    widget_token,
)


def sign_in(client: TestClient) -> dict[str, str]:
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def widget_deployment(client: TestClient, app: dict) -> dict:
    deployments = client.get(f"/console/api/apps/{app['id']}/deployments").json()
    return next(d for d in deployments if d["kind"] == "widget")


def set_limits(client: TestClient, app: dict, **values: int | None) -> dict:
    csrf = sign_in(client)
    deployment = widget_deployment(client, app)
    response = client.put(f"/console/api/deployments/{deployment['id']}/rate-limits", json=values, headers=csrf)
    assert response.status_code == 200, response.text
    client.cookies.clear()
    return deployment


def test_console_reads_and_saves_rate_limits(client: TestClient) -> None:
    app = ready_app(client)
    csrf = sign_in(client)
    deployment = widget_deployment(client, app)
    url = f"/console/api/deployments/{deployment['id']}/rate-limits"

    unsaved = client.get(url).json()
    assert unsaved["values"]["messages_per_end_user_per_minute"] is None
    assert unsaved["effective"] == {
        "messages_per_end_user_per_minute": 20,
        "messages_per_deployment_per_minute": 300,
        "max_active_runs": 20,
        "session_starts_per_ip_per_minute": 30,
        "messages_per_api_key_per_minute": 60,
    }

    saved = client.put(url, json={"messages_per_end_user_per_minute": 10, "max_active_runs": 0}, headers=csrf)
    assert saved.status_code == 200
    assert saved.json()["effective"]["messages_per_end_user_per_minute"] == 10
    assert saved.json()["effective"]["max_active_runs"] == 0

    invalid = client.put(url, json={"max_active_runs": -1}, headers=csrf)
    assert (invalid.status_code, invalid.json()["code"]) == (422, "invalid_rate_limits")
    missing = client.get(f"/console/api/deployments/{uuid4()}/rate-limits")
    assert (missing.status_code, missing.json()["code"]) == (404, "deployment_not_found")


def test_chatting_too_fast_returns_429_with_retry_after(client: TestClient) -> None:
    app = ready_app(client)
    set_limits(client, app, messages_per_end_user_per_minute=1)
    use_scripted_model(client, ["Hi"])
    headers = widget_token(client, app)

    first = client.post("/widget/api/chat", json={"query": "Hello"}, headers=headers)
    assert first.status_code == 200
    second = client.post("/widget/api/chat", json={"query": "Again"}, headers=headers)

    assert second.status_code == 429
    assert second.json()["code"] == "rate_limited"
    assert 1 <= int(second.headers["Retry-After"]) <= 60
    assert second.json()["retry_after"] == int(second.headers["Retry-After"])


def test_busy_deployment_returns_too_many_active_runs(client: TestClient) -> None:
    app = ready_app(client)
    set_limits(client, app, max_active_runs=1)
    headers = widget_token(client, app)
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    owner = owner_of(services.widget.admit_token(headers["Authorization"].removeprefix("Bearer ")))
    conversation = services.chat.conversations.start_conversation(owner, "guest", title="Pending")
    services.chat.conversations.create_run(
        owner, conversation, NewRun(role="guest", role_ids=(RoleId(uuid4()),), query="Pending", variables={})
    )

    busy = client.post("/widget/api/chat", json={"query": "Hello"}, headers=headers)

    assert (busy.status_code, busy.json()["code"], busy.headers["Retry-After"]) == (429, "too_many_active_runs", "5")


def test_session_starts_are_limited_per_ip(client: TestClient) -> None:
    app = ready_app(client)
    set_limits(client, app, session_starts_per_ip_per_minute=1)
    request = {
        "app_code": app["app_code"],
        "site_key": app["site_key"],
        "session_id": "browser-9-5f0e2c7a-4b1d-4e8a-9c3f-2d6b",
        "origin": HOST_ORIGIN,
    }
    first_ip = TestClient(client.app, client=("203.0.113.7", 5000))
    forged = {"X-Forwarded-For": "198.51.100.9"}

    assert first_ip.post("/widget/api/session/anonymous", json=request).status_code == 200
    refused = first_ip.post("/widget/api/session/anonymous", json=request, headers=forged)
    assert (refused.status_code, refused.json()["code"]) == (429, "rate_limited")
    other_ip = TestClient(client.app, client=("198.51.100.1", 5000))
    assert other_ip.post("/widget/api/session/anonymous", json=request).status_code == 200
