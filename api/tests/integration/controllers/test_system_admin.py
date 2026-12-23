"""The operator's area: every workspace, and locking one (spec P6-10)."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

API = "/console/api"
OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "Owner-password1"}
VISITOR = {"workspace_name": "Mine", "email": "visitor@example.com", "name": "Visitor", "password": "Visitor-password1"}


def csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def sign_in(client: TestClient, person: dict[str, str]) -> tuple[int, str]:
    answer = client.post(f"{API}/login", json={"email": person["email"], "password": person["password"]})
    return answer.status_code, answer.json().get("code", "")


def sign_up_visitor(client: TestClient) -> TestClient:
    """Someone who signed up; `client` is the operator."""
    client.post(f"{API}/setup", json=OWNER)
    sign_in(client, OWNER)
    client.put(f"{API}/system/sign-up", json={"enabled": True}, headers=csrf(client))
    other = TestClient(client.app)
    assert other.post(f"{API}/sign-up", json=VISITOR).status_code == 201
    return other


@pytest.fixture
def visitor(client: TestClient) -> TestClient:
    return sign_up_visitor(client)


def workspace(client: TestClient, search: str) -> dict:
    page = client.get(f"{API}/system/workspaces", params={"search": search}).json()
    assert page["total"] == 1, page
    return page["items"][0]


def lock(client: TestClient, workspace_id: str, *, locked: bool) -> int:
    answer = client.put(f"{API}/system/workspaces/{workspace_id}/lock", json={"locked": locked}, headers=csrf(client))
    return answer.status_code


def test_the_operator_sees_every_workspace_with_its_size(client: TestClient, visitor: TestClient) -> None:
    visitor.post(f"{API}/apps", json={"name": "Support"}, headers=csrf(visitor))

    page = client.get(f"{API}/system/workspaces").json()
    mine = workspace(client, "VISITOR@")

    assert [item["name"] for item in page["items"]] == ["Mine", "Default"]
    assert (mine["agents"], mine["members"], mine["documents"], mine["locked"]) == (1, 1, 0, False)
    assert client.get(f"{API}/me").json()["is_system_admin"] is True
    assert visitor.get(f"{API}/me").json()["is_system_admin"] is False


def test_nobody_enters_a_locked_workspace_until_it_is_unlocked(client: TestClient, visitor: TestClient) -> None:
    workspace_id = workspace(client, "Mine")["id"]

    assert lock(client, workspace_id, locked=True) == 204

    assert visitor.get(f"{API}/me").status_code == 401
    assert visitor.post(f"{API}/refresh").status_code == 401
    assert sign_in(visitor, VISITOR) == (403, "workspace_locked")
    assert sign_in(visitor, VISITOR | {"password": "wrong-password"}) == (401, "invalid_credentials")
    assert workspace(client, "Mine")["locked"] is True

    assert lock(client, workspace_id, locked=False) == 204
    assert sign_in(visitor, VISITOR)[0] == 200


def test_a_locked_workspace_answers_no_api_key(client: TestClient, visitor: TestClient) -> None:
    app_id = visitor.post(f"{API}/apps", json={"name": "Support"}, headers=csrf(visitor)).json()["id"]
    api = visitor.put(f"{API}/apps/{app_id}/deployments/api", json={"enabled": True}, headers=csrf(visitor)).json()[
        "id"
    ]
    key = visitor.post(
        f"{API}/deployments/{api}/api-keys", json={"name": "Key", "identity_mode": "server_key"}, headers=csrf(visitor)
    ).json()["secret"]
    headers = {"Authorization": f"Bearer {key}"}
    before = client.get("/v1/conversations?external_user_id=u1", headers=headers).status_code

    lock(client, workspace(client, "Mine")["id"], locked=True)

    assert (before, client.get("/v1/conversations?external_user_id=u1", headers=headers).status_code) == (200, 401)


def test_the_operator_cannot_lock_their_own_workspace_or_an_unknown_one(
    client: TestClient, visitor: TestClient
) -> None:
    assert lock(client, workspace(client, "Default")["id"], locked=True) == 409
    assert lock(client, str(uuid4()), locked=True) == 404
    assert sign_in(visitor, VISITOR)[0] == 200
