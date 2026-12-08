"""The workspace `member` role end to end (spec P2-07)."""

from fastapi.testclient import TestClient

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "owner-password"}
ADMIN = {"email": "admin@example.com", "name": "Admin", "password": "admin-password", "role": "admin"}
STAFF = {"email": "staff@example.com", "name": "Staff", "password": "staff-password", "role": "member"}


def sign_in(client: TestClient, email: str, password: str) -> dict[str, str]:
    client.cookies.clear()
    response = client.post("/console/api/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def setup_workspace(client: TestClient) -> tuple[dict, dict, dict]:
    """Owner, an admin, an app with roles `internal` and `staff`, and a private page mapping all three roles."""
    client.post("/console/api/setup", json=OWNER)
    csrf = sign_in(client, OWNER["email"], OWNER["password"])
    assert client.post("/console/api/members", json=ADMIN, headers=csrf).status_code == 201
    app = client.post("/console/api/apps", json={"name": "HR Bot"}, headers=csrf).json()
    internal = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": "internal"}, headers=csrf).json()
    staff = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": "staff"}, headers=csrf).json()
    page = client.put(
        f"/console/api/apps/{app['id']}/deployments/standalone",
        json={
            "enabled": True,
            "access_mode": "private",
            "owner_role_id": internal["id"],
            "admin_role_id": internal["id"],
            "member_role_id": staff["id"],
        },
        headers=csrf,
    )
    assert page.status_code == 200, page.text
    return app, staff, page.json()


def test_admin_adds_a_member_who_chats_on_the_private_page(client: TestClient) -> None:
    app, _, page = setup_workspace(client)
    admin_csrf = sign_in(client, ADMIN["email"], ADMIN["password"])
    added = client.post("/console/api/members", json=STAFF, headers=admin_csrf)
    assert (added.status_code, added.json()["role"]) == (201, "member")

    csrf = sign_in(client, STAFF["email"], STAFF["password"])
    assert client.get("/console/api/me").json()["role"] == "member"
    pages = client.get("/console/api/me/chat-pages").json()
    assert pages == [{"app_name": "HR Bot", "deployment_name": page["name"], "code": page["code"]}]
    session = client.post(f"/console/api/deployments/standalone/{page['code']}/session", headers=csrf)
    assert session.status_code == 200, session.text
    assert session.json()["caller"]["roles"] == ["staff"]
    assert session.json()["caller"]["attributes"]["email"] == STAFF["email"]
    assert client.post("/console/api/logout", headers=csrf).status_code == 204


def test_members_are_refused_everywhere_else(client: TestClient) -> None:
    app, _, _ = setup_workspace(client)
    owner_csrf = sign_in(client, OWNER["email"], OWNER["password"])
    client.post("/console/api/members", json=STAFF, headers=owner_csrf)
    csrf = sign_in(client, STAFF["email"], STAFF["password"])

    refused = [
        client.get("/console/api/apps"),
        client.get(f"/console/api/apps/{app['id']}"),
        client.get("/console/api/members"),
        client.post("/console/api/members", json={**STAFF, "email": "x@example.com"}, headers=csrf),
        client.get("/console/api/deployments/console/active"),
        client.post("/console/api/deployments/console/session", headers=csrf),
        client.get(f"/console/api/apps/{app['id']}/deployments"),
        client.get("/console/api/providers"),
    ]

    assert {(response.status_code, response.json()["code"]) for response in refused} == {(403, "forbidden")}


def test_who_may_manage_whom(client: TestClient) -> None:
    setup_workspace(client)
    owner_csrf = sign_in(client, OWNER["email"], OWNER["password"])
    staff = client.post("/console/api/members", json=STAFF, headers=owner_csrf).json()
    members = client.get("/console/api/members").json()
    admin_id = next(m["account_id"] for m in members if m["role"] == "admin")
    owner_id = next(m["account_id"] for m in members if m["role"] == "owner")

    admin_csrf = sign_in(client, ADMIN["email"], ADMIN["password"])
    new_admin = client.post("/console/api/members", json={**ADMIN, "email": "a2@example.com"}, headers=admin_csrf)
    as_owner = client.post("/console/api/members", json={**STAFF, "role": "owner"}, headers=admin_csrf)
    remove_owner = client.delete(f"/console/api/members/{owner_id}", headers=admin_csrf)
    remove_member = client.delete(f"/console/api/members/{staff['account_id']}", headers=admin_csrf)

    assert (new_admin.status_code, new_admin.json()["code"]) == (403, "forbidden")
    assert as_owner.status_code == 422
    assert "detail" in as_owner.json()
    assert (remove_owner.status_code, remove_owner.json()["code"]) == (403, "forbidden")
    assert remove_member.status_code == 204
    owner_csrf = sign_in(client, OWNER["email"], OWNER["password"])
    assert client.delete(f"/console/api/members/{admin_id}", headers=owner_csrf).status_code == 204


def test_unmapped_member_and_deleted_role(client: TestClient) -> None:
    app, staff_role, page = setup_workspace(client)
    owner_csrf = sign_in(client, OWNER["email"], OWNER["password"])
    client.post("/console/api/members", json=STAFF, headers=owner_csrf)
    assert client.delete(f"/console/api/apps/roles/{staff_role['id']}", headers=owner_csrf).status_code == 204

    csrf = sign_in(client, STAFF["email"], STAFF["password"])
    assert client.get("/console/api/me/chat-pages").json() == []
    refused = client.post(f"/console/api/deployments/standalone/{page['code']}/session", headers=csrf)
    assert (refused.status_code, refused.json()["code"]) == (403, "standalone_role_not_mapped")
