"""Managing several deployments per app and the readiness endpoint (spec P2-08 examples 3, 6, 16, 17)."""

from fastapi.testclient import TestClient

from tests.integration.controllers.test_widget_chat import OWNER, ready_app


def sign_in(client: TestClient) -> dict[str, str]:
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def test_create_update_rotate_and_delete_deployments(client: TestClient) -> None:
    app = ready_app(client)
    csrf = sign_in(client)
    base = f"/console/api/apps/{app['id']}/deployments"
    widgets = [d for d in client.get(base).json() if d["kind"] == "widget"]
    primary = widgets[0]

    second = client.post(base, json={"kind": "widget", "name": "Docs site"}, headers=csrf)
    assert second.status_code == 201, second.text
    assert (second.json()["enabled"], second.json()["site_key"].startswith("pk_")) == (False, True)
    dep = second.json()

    patched = client.patch(
        f"/console/api/deployments/{dep['id']}",
        json={"allowed_origins": ["https://Docs.Example.com/"], "enabled": True},
        headers=csrf,
    )
    assert patched.status_code == 200, patched.text
    assert (patched.json()["allowed_origins"], patched.json()["enabled"], patched.json()["name"]) == (
        ["https://docs.example.com"],
        True,
        "Docs site",
    )
    wrong_kind = client.patch(f"/console/api/deployments/{dep['id']}", json={"member_role_id": None}, headers=csrf)
    assert (wrong_kind.status_code, wrong_kind.json()["code"]) == (422, "invalid_deployment_settings")
    no_role = client.patch(f"/console/api/deployments/{dep['id']}", json={"anonymous_enabled": True}, headers=csrf)
    assert (no_role.status_code, no_role.json()["code"]) == (422, "invalid_deployment_settings")

    rotated = client.post(f"/console/api/deployments/{dep['id']}/site-key", headers=csrf)
    assert rotated.json()["site_key"] != dep["site_key"]

    primary_delete = client.delete(f"/console/api/deployments/{primary['id']}", headers=csrf)
    assert (primary_delete.status_code, primary_delete.json()["code"]) == (422, "primary_deployment")
    assert client.delete(f"/console/api/deployments/{dep['id']}", headers=csrf).status_code == 204
    assert [d["id"] for d in client.get(base).json() if d["kind"] == "widget"] == [primary["id"]]

    console = client.post(base, json={"kind": "console", "name": "x"}, headers=csrf)
    assert console.status_code == 422


def test_standalone_and_api_deployments_from_the_generic_endpoints(client: TestClient) -> None:
    app = ready_app(client)
    csrf = sign_in(client)
    roles = client.get(f"/console/api/apps/{app['id']}/roles").json()
    guest = next(role["id"] for role in roles if role["name"] == "guest")
    base = f"/console/api/apps/{app['id']}/deployments"

    page = client.post(base, json={"kind": "standalone", "name": "Help page"}, headers=csrf).json()
    refused = client.patch(
        f"/console/api/deployments/{page['id']}", json={"enabled": True, "access_mode": "public"}, headers=csrf
    )
    assert (refused.status_code, refused.json()["code"]) == (422, "invalid_role_mapping")
    public = client.patch(
        f"/console/api/deployments/{page['id']}",
        json={"enabled": True, "access_mode": "public", "anonymous_role_id": guest},
        headers=csrf,
    )
    assert (public.status_code, public.json()["anonymous_enabled"]) == (200, True)
    assert client.get(f"/widget/api/standalone/{page['code']}").json()["access_mode"] == "public"

    api = client.post(base, json={"kind": "api", "name": "n8n"}, headers=csrf).json()
    renamed = client.patch(f"/console/api/deployments/{api['id']}", json={"name": "Telegram"}, headers=csrf)
    assert renamed.json()["name"] == "Telegram"


def test_readiness_reports_what_blocks_chat(client: TestClient) -> None:
    app = ready_app(client)
    csrf = sign_in(client)
    url = f"/console/api/apps/{app['id']}/readiness"

    ready = client.get(url).json()
    assert ready["ready"] is True, ready

    role = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": "staff"}, headers=csrf).json()
    page = client.post(
        f"/console/api/apps/{app['id']}/deployments", json={"kind": "standalone", "name": "Staff"}, headers=csrf
    ).json()
    client.patch(
        f"/console/api/deployments/{page['id']}",
        json={"enabled": True, "access_mode": "private", "owner_role_id": role["id"]},
        headers=csrf,
    )
    blocked = client.get(url).json()

    assert blocked["ready"] is False
    failing = {(c["code"], c["status"], c["subject"]["name"]) for c in blocked["checks"] if c["status"] != "done"}
    assert failing == {
        ("role_prompt_unpublished", "blocked", "staff"),
        ("deployment_role_unready", "blocked", "Staff"),
    }
    fix = next(c["fix"] for c in blocked["checks"] if c["code"] == "deployment_role_unready" and c["status"] != "done")
    assert fix == f"/agents/{app['id']}/deployments/{page['id']}"
