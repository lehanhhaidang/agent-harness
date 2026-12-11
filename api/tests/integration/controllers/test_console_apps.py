"""Apps, roles, and prompt versioning end to end against real PostgreSQL and Redis."""

from fastapi.testclient import TestClient

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "owner-password"}


def signed_in(client: TestClient) -> dict[str, str]:
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def create_app(client: TestClient, csrf: dict[str, str], name: str = "Support") -> dict:
    body = {
        "name": name,
        "allowed_origins": ["https://Shop.example.com/"],
        "model": {"provider": "openai", "model": "m"},
    }
    response = client.post("/console/api/apps", json=body, headers=csrf)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_list_update_and_rotate(client: TestClient) -> None:
    csrf = signed_in(client)
    app = create_app(client, csrf)

    assert app["allowed_origins"] == ["https://shop.example.com"]
    assert app["site_key"].startswith("pk_")
    assert [a["id"] for a in client.get("/console/api/apps").json()] == [app["id"]]

    duplicate = client.post("/console/api/apps", json={"name": "Support"}, headers=csrf)
    assert (duplicate.status_code, duplicate.json()["code"]) == (409, "app_name_taken")

    rotated = client.post(f"/console/api/apps/{app['id']}/site-key", headers=csrf).json()
    assert rotated["site_key"] != app["site_key"]


def test_roles_and_anonymous_access(client: TestClient) -> None:
    csrf = signed_in(client)
    app = create_app(client, csrf)
    settings = {"name": "Support", "anonymous_enabled": True, "anonymous_role": "guest"}

    missing = client.put(f"/console/api/apps/{app['id']}", json=settings, headers=csrf)
    assert (missing.status_code, missing.json()["code"]) == (422, "invalid_app_settings")

    guest = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": "guest"}, headers=csrf).json()
    updated = client.put(f"/console/api/apps/{app['id']}", json=settings, headers=csrf)
    assert updated.json()["anonymous_role"] == "guest"

    in_use = client.delete(f"/console/api/apps/roles/{guest['id']}", headers=csrf)
    assert (in_use.status_code, in_use.json()["code"]) == (409, "role_in_use")


def test_prompt_draft_publish_history_and_rollback(client: TestClient) -> None:
    csrf = signed_in(client)
    app = create_app(client, csrf)
    role = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": "customer"}, headers=csrf).json()
    base = f"/console/api/apps/roles/{role['id']}/prompt"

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


def test_deleting_a_role_removes_its_prompt_history(client: TestClient) -> None:
    csrf = signed_in(client)
    app = create_app(client, csrf)
    role = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": "customer"}, headers=csrf).json()
    base = f"/console/api/apps/roles/{role['id']}/prompt"
    client.put(f"{base}/draft", json={"content": "Hello"}, headers=csrf)
    client.post(f"{base}/publish", headers=csrf)

    assert client.delete(f"/console/api/apps/roles/{role['id']}", headers=csrf).status_code == 204
    assert client.get(base).json()["code"] == "role_not_found"


def test_create_with_a_starter_prompt_is_ready_to_chat(client: TestClient) -> None:
    csrf = signed_in(client)
    body = {"name": "Helpdesk", "model": {"provider": "openai", "model": "m"}, "starter_prompt": "Be brief."}
    app = client.post("/console/api/apps", json=body, headers=csrf).json()

    [role] = client.get(f"/console/api/apps/{app['id']}/roles").json()
    assert (role["name"], role["published_version"]) == ("default", 1)
    prompt = client.get(f"/console/api/apps/roles/{role['id']}/prompt").json()
    assert prompt["draft"] == "Be brief."
    assert [v["version"] for v in prompt["history"]] == [1]
    codes = {
        check["code"]: check["status"]
        for check in client.get(f"/console/api/apps/{app['id']}/readiness").json()["checks"]
    }
    assert codes.get("role_prompt_unpublished", "done") == "done"
