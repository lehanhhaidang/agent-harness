"""Spec UI-02: admins chat with an app's draft prompt on its hidden playground deployment."""

from dataclasses import replace

from fastapi.testclient import TestClient

from extensions.application_services import ApplicationServices
from tests.fakes.chat import ScriptedRunner
from tests.integration.controllers.test_widget_chat import OWNER, InlineQueue, sse


def _signed_in_app(client: TestClient) -> tuple[dict, dict[str, str]]:
    """An app whose published prompt and draft differ."""
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}
    client.put(
        "/console/api/providers/openai/credentials", json={"values": {"api_key": "sk-test-000000"}}, headers=csrf
    )
    body = {"name": "Support", "model": {"provider": "openai", "model": "gpt-test"}}
    app = client.post("/console/api/apps", json=body, headers=csrf).json()
    prompt = f"/console/api/apps/{app['id']}/prompt"
    client.put(f"{prompt}/draft", json={"content": "Published words."}, headers=csrf)
    client.post(f"{prompt}/publish", headers=csrf)
    client.put(f"{prompt}/draft", json={"content": "Draft words."}, headers=csrf)
    return app, csrf


def _scripted(client: TestClient) -> ScriptedRunner:
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    runner = ScriptedRunner(chunks=["Hi"])
    worker = replace(services.chat_runs, model=runner)
    chat = replace(services.chat, queue=InlineQueue(worker))
    client.app.state.services = replace(services, chat=chat, chat_runs=worker)  # pyrefly: ignore[missing-attribute]
    return runner


def test_playground_answers_with_the_draft_and_stays_hidden(client: TestClient) -> None:
    app, csrf = _signed_in_app(client)
    runner = _scripted(client)

    started = client.post(f"/console/api/apps/{app['id']}/playground/session", headers=csrf)
    again = client.post(f"/console/api/apps/{app['id']}/playground/session", headers=csrf).json()

    assert started.status_code == 200
    session = started.json()
    assert session["caller"]["app_id"] == app["id"]
    assert session["app_code"] == again["app_code"]
    auth = {"Authorization": f"Bearer {session['token']}"}

    frames = sse(client.post("/widget/api/chat", json={"query": "Hello"}, headers=auth).text)
    assert frames[-1][1] == "message_end"
    assert runner.requests[-1].system_prompt == "Draft words."
    assert runner.requests[-1].can_pause is False

    embed = client.get(f"/widget/api/apps/{session['app_code']}").json()
    assert (embed["console_sign_in"], embed["history_enabled"]) == (True, False)
    assert client.get("/widget/api/conversations", headers=auth).status_code == 403

    kinds = [d["kind"] for d in client.get(f"/console/api/apps/{app['id']}/deployments").json()]
    assert kinds == []  # the playground stays hidden, and a new agent has no deployment (spec AC-02, item 3)


def test_playground_for_an_unknown_app_is_not_found(client: TestClient) -> None:
    _, csrf = _signed_in_app(client)

    response = client.post("/console/api/apps/00000000-0000-0000-0000-000000000000/playground/session", headers=csrf)

    assert (response.status_code, response.json()["code"]) == (404, "app_not_found")
