"""Admin API end to end: setup, sign-in cookies, CSRF, refresh rotation, members."""

from fastapi.testclient import TestClient

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "owner-password"}


def run_setup(client: TestClient) -> None:
    assert client.post("/console/api/setup", json=OWNER).status_code == 201


def sign_in(client: TestClient, email: str = OWNER["email"], password: str = OWNER["password"]) -> str:
    response = client.post("/console/api/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return client.cookies["csrf_token"]


def test_setup_status_and_single_setup(client: TestClient) -> None:
    assert client.get("/console/api/setup").json() == {
        "done": False,
        "init_password_required": False,
        "sign_up_allowed": False,
    }

    run_setup(client)

    assert client.get("/console/api/setup").json()["done"] is True
    second = client.post("/console/api/setup", json=OWNER)
    assert (second.status_code, second.json()["code"]) == (409, "setup_already_done")


def test_sign_in_sets_http_only_cookies_and_admits(client: TestClient) -> None:
    run_setup(client)

    response = client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})

    set_cookie = response.headers.get_list("set-cookie")
    assert any(c.startswith("access_token=") and "HttpOnly" in c and "SameSite=lax" in c for c in set_cookie)
    assert any(c.startswith("csrf_token=") and "HttpOnly" not in c for c in set_cookie)
    me = client.get("/console/api/me").json()
    assert me["role"] == "owner"


def test_wrong_password_and_missing_session_are_rejected(client: TestClient) -> None:
    run_setup(client)

    wrong = client.post("/console/api/login", json={"email": OWNER["email"], "password": "nope"})
    assert (wrong.status_code, wrong.json()["code"]) == (401, "invalid_credentials")
    assert client.get("/console/api/me").status_code == 401


def test_unsafe_requests_need_a_matching_csrf_token(client: TestClient) -> None:
    run_setup(client)
    csrf = sign_in(client)
    new_admin = {"email": "admin@example.com", "name": "Admin", "password": "admin-password"}

    assert client.post("/console/api/members", json=new_admin).status_code == 403
    forged = client.post("/console/api/members", json=new_admin, headers={"X-CSRF-Token": "forged.token"})
    assert forged.status_code == 403
    created = client.post("/console/api/members", json=new_admin, headers={"X-CSRF-Token": csrf})
    assert created.status_code == 201
    assert [m["role"] for m in client.get("/console/api/members").json()] == ["owner", "admin"]


def test_refresh_rotates_and_rejects_reuse(client: TestClient) -> None:
    run_setup(client)
    sign_in(client)
    old_refresh = client.cookies["refresh_token"]

    assert client.post("/console/api/refresh").status_code == 200
    assert client.cookies["refresh_token"] != old_refresh

    client.cookies.clear()
    client.cookies.set("refresh_token", old_refresh)
    reused = client.post("/console/api/refresh")
    assert (reused.status_code, reused.json()["code"]) == (401, "invalid_session")


def test_admin_cannot_manage_members_and_logout_ends_the_session(client: TestClient) -> None:
    run_setup(client)
    owner_csrf = sign_in(client)
    admin = {"email": "admin@example.com", "name": "Admin", "password": "admin-password"}
    client.post("/console/api/members", json=admin, headers={"X-CSRF-Token": owner_csrf})
    client.cookies.clear()

    admin_csrf = sign_in(client, admin["email"], admin["password"])
    other = {"email": "x@example.com", "name": "X", "password": "x-password"}
    denied = client.post("/console/api/members", json=other, headers={"X-CSRF-Token": admin_csrf})
    assert (denied.status_code, denied.json()["code"]) == (403, "forbidden")

    assert client.post("/console/api/logout", headers={"X-CSRF-Token": admin_csrf}).status_code == 204
    assert client.post("/console/api/refresh").status_code == 401
