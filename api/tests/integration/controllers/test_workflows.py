"""Workflow drafts, publishing, versions, and turning on (spec P4-05, items 1, 2, and 10): real PostgreSQL."""

from fastapi.testclient import TestClient

from tests.integration.controllers.test_console_auth import run_setup, sign_in
from tests.integration.controllers.test_member_role import STAFF

BASE = "/console/api/workflows"


def owner(client: TestClient) -> dict[str, str]:
    run_setup(client)
    return {"X-CSRF-Token": sign_in(client)}


def template_graph(text: str) -> dict:
    return {
        "nodes": [
            {"key": "start", "type": "start", "title": "Start", "position": {"x": 0, "y": 0}, "settings": {}},
            {
                "key": "say",
                "type": "template",
                "title": "Say",
                "position": {"x": 200, "y": 0},
                "settings": {"text": text},
            },
            {"key": "end", "type": "end", "title": "End", "position": {"x": 400, "y": 0}, "settings": {}},
        ],
        "edges": [
            {"source": "start", "handle": "out", "target": "say"},
            {"source": "say", "handle": "out", "target": "end"},
        ],
    }


def test_a_workflow_is_drafted_published_restored_and_turned_on(client: TestClient) -> None:
    csrf = owner(client)
    created = client.post(BASE, json={"name": "Morning news"}, headers=csrf)
    assert created.status_code == 201
    workflow = created.json()
    assert [n["type"] for n in workflow["draft"]["nodes"]] == ["start", "end"]
    assert (workflow["enabled"], workflow["published_version"]) == (False, None)
    url = f"{BASE}/{workflow['id']}"

    off = client.put(f"{url}/enabled", json={"enabled": True}, headers=csrf)
    assert (off.status_code, off.json()["code"]) == (422, "workflow_not_published")

    saved = client.put(f"{url}/draft", json={"graph": template_graph("Hello {{start.nothing}}")}, headers=csrf)
    assert saved.status_code == 200
    assert saved.json()["problems"] == [{"code": "unknown_field", "node": "say", "setting": "text"}]
    refused = client.post(f"{url}/publish", headers=csrf)
    assert (refused.status_code, refused.json()["code"]) == (422, "invalid_workflow")
    assert refused.json()["problems"][0]["node"] == "say"

    client.put(f"{url}/draft", json={"graph": template_graph("Hello at {{start.time}}")}, headers=csrf)
    first = client.post(f"{url}/publish", headers=csrf)
    assert (first.status_code, first.json()["version"]) == (201, 1)
    client.put(f"{url}/draft", json={"graph": template_graph("Bye")}, headers=csrf)
    assert client.post(f"{url}/publish", headers=csrf).json()["version"] == 2
    assert [v["version"] for v in client.get(f"{url}/versions").json()] == [2, 1]

    restored = client.post(f"{url}/versions/1/restore", headers=csrf).json()
    assert restored["draft"]["nodes"][1]["settings"]["text"] == "Hello at {{start.time}}"
    assert restored["published_version"] == 2

    on = client.put(f"{url}/enabled", json={"enabled": True}, headers=csrf)
    assert (on.status_code, on.json()["enabled"]) == (200, True)
    actions = [e["action"] for e in client.get("/console/api/audit-events").json()]
    assert {"workflow.published", "workflow.turned_on"} <= set(actions)


def test_a_draft_that_is_not_a_graph_is_not_saved(client: TestClient) -> None:
    csrf = owner(client)
    workflow = client.post(BASE, json={"name": "Broken"}, headers=csrf).json()
    bad = client.put(
        f"{BASE}/{workflow['id']}/draft", json={"graph": {"nodes": [{"key": "x", "type": "robot"}]}}, headers=csrf
    )
    assert (bad.status_code, bad.json()["code"], bad.json()["reason"]) == (422, "invalid_graph", "unknown_type")
    assert client.get(f"{BASE}/{workflow['id']}").json()["draft"] == workflow["draft"]


def test_names_are_unique_and_members_cannot_see_workflows(client: TestClient) -> None:
    csrf = owner(client)
    client.post(BASE, json={"name": "Daily"}, headers=csrf)
    taken = client.post(BASE, json={"name": "Daily"}, headers=csrf)
    assert (taken.status_code, taken.json()["code"]) == (409, "workflow_name_taken")

    client.post("/console/api/members", json=STAFF, headers=csrf)
    client.cookies.clear()
    sign_in(client, STAFF["email"], STAFF["password"])
    assert client.get(BASE).status_code == 403


def test_deleting_a_workflow_removes_its_versions(client: TestClient) -> None:
    csrf = owner(client)
    workflow = client.post(BASE, json={"name": "Temp"}, headers=csrf).json()
    url = f"{BASE}/{workflow['id']}"
    client.post(f"{url}/publish", headers=csrf)
    assert client.delete(url, headers=csrf).status_code == 204
    assert client.get(f"{url}/versions").json()["code"] == "workflow_not_found"
    assert client.get(f"{url}/versions/1").status_code == 404
