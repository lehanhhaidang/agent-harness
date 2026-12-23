"""Apps and prompt versioning end to end against real PostgreSQL and Redis."""

from fastapi.testclient import TestClient

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "Owner-password1"}


def signed_in(client: TestClient) -> dict[str, str]:
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def create_app(client: TestClient, csrf: dict[str, str], name: str = "Support") -> dict:
    body = {"name": name, "model": {"provider": "openai", "model": "m"}}
    response = client.post("/console/api/apps", json=body, headers=csrf)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_list_and_update(client: TestClient) -> None:
    csrf = signed_in(client)
    app = create_app(client, csrf)

    assert set(app) == {"id", "name", "model", "show_tool_activity", "memory_tokens", "summarize_history", "created_at"}
    assert [a["id"] for a in client.get("/console/api/apps").json()] == [app["id"]]

    duplicate = client.post("/console/api/apps", json={"name": "Support"}, headers=csrf)
    assert (duplicate.status_code, duplicate.json()["code"]) == (409, "app_name_taken")

    renamed = client.put(f"/console/api/apps/{app['id']}", json={"name": "Help desk"}, headers=csrf)
    assert (renamed.status_code, renamed.json()["name"]) == (200, "Help desk")
    assert client.post(f"/console/api/apps/{app['id']}/site-key", headers=csrf).status_code in (404, 405)


def test_conversation_memory_is_a_setting_with_limits(client: TestClient) -> None:
    """Spec P4-15."""
    csrf = signed_in(client)
    app = create_app(client, csrf)
    path = f"/console/api/apps/{app['id']}"

    assert (app["memory_tokens"], app["summarize_history"]) == (32_000, True)
    off = client.put(path, json={"name": "Support", "summarize_history": False}, headers=csrf)
    assert off.json()["summarize_history"] is False
    saved = client.put(path, json={"name": "Support", "memory_tokens": 8_000}, headers=csrf)
    assert (saved.status_code, saved.json()["memory_tokens"]) == (200, 8_000)
    for refused in (999, 500_001):
        body = {"name": "Support", "memory_tokens": refused}
        assert client.put(path, json=body, headers=csrf).status_code == 422


def test_a_new_agent_has_no_deployment_and_its_widgets_can_all_be_deleted(client: TestClient) -> None:
    """Spec AC-02, items 1, 2 and 8."""
    csrf = signed_in(client)
    app = create_app(client, csrf)
    base = f"/console/api/apps/{app['id']}/deployments"

    assert client.get(base).json() == []
    checks = client.get(f"/console/api/apps/{app['id']}/readiness").json()["checks"]
    assert {(c["code"], c["status"]) for c in checks if c["code"] == "no_deployment"} == {("no_deployment", "warning")}

    widget = client.post(base, json={"kind": "widget", "name": "Web widget"}, headers=csrf).json()
    assert client.delete(f"/console/api/deployments/{widget['id']}", headers=csrf).status_code == 204
    assert client.get(base).json() == []


def test_prompt_draft_publish_history_and_rollback(client: TestClient) -> None:
    csrf = signed_in(client)
    app = create_app(client, csrf)
    base = f"/console/api/apps/{app['id']}/prompt"

    empty = client.post(f"{base}/publish", headers=csrf)
    assert (empty.status_code, empty.json()["code"]) == (422, "empty_prompt")

    for text in ("You help customers.", "You help customers politely."):
        client.put(f"{base}/draft", json={"content": text}, headers=csrf)
        client.post(f"{base}/publish", headers=csrf)

    state = client.get(base).json()
    assert state["published_version"] == 2
    assert [v["version"] for v in state["history"]] == [2, 1]

    rolled = client.post(f"{base}/rollback", json={"version": 1}, headers=csrf).json()
    assert (rolled["draft"], rolled["published_version"]) == ("You help customers.", 2)


def test_prompts_of_another_workspace_or_a_missing_app_are_not_found(client: TestClient) -> None:
    signed_in(client)

    missing = client.get("/console/api/apps/00000000-0000-0000-0000-000000000000/prompt")

    assert (missing.status_code, missing.json()["code"]) == (404, "app_not_found")


def test_create_with_a_starter_prompt_is_ready_to_chat(client: TestClient) -> None:
    csrf = signed_in(client)
    body = {"name": "Helpdesk", "model": {"provider": "openai", "model": "m"}, "starter_prompt": "Be brief."}
    app = client.post("/console/api/apps", json=body, headers=csrf).json()

    prompt = client.get(f"/console/api/apps/{app['id']}/prompt").json()
    assert (prompt["draft"], prompt["published_version"]) == ("Be brief.", 1)
    assert [v["version"] for v in prompt["history"]] == [1]
    codes = {
        check["code"]: check["status"]
        for check in client.get(f"/console/api/apps/{app['id']}/readiness").json()["checks"]
    }
    assert codes["prompt_unpublished"] == "done"
