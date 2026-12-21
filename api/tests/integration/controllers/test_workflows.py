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
        "version": 1,
        "nodes": [
            {
                "version": 1,
                "key": "start",
                "type": "start",
                "title": "Start",
                "position": {"x": 0, "y": 0},
                "settings": {},
            },
            {
                "version": 1,
                "key": "say",
                "type": "template",
                "title": "Say",
                "position": {"x": 200, "y": 0},
                "settings": {"text": text},
            },
            {"version": 1, "key": "end", "type": "end", "title": "End", "position": {"x": 400, "y": 0}, "settings": {}},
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
        f"{BASE}/{workflow['id']}/draft",
        json={"graph": {"version": 1, "nodes": [{"version": 1, "key": "x", "type": "robot"}]}},
        headers=csrf,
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


def test_versions_and_invalid_filters_block_publish(client: TestClient) -> None:
    csrf = owner(client)
    created = client.post(BASE, json={"name": "Filter"}, headers=csrf).json()
    url = f"{BASE}/{created['id']}"
    graph = template_graph("text")
    graph.pop("version")
    invalid = client.put(f"{url}/draft", headers=csrf, json={"graph": graph})
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "invalid_graph"
    graph["version"] = 1
    step = graph["nodes"][1]
    step.update(type="filter", version=99)
    saved = client.put(f"{url}/draft", headers=csrf, json={"graph": graph})
    assert saved.json()["problems"][0]["code"] == "node_version_unavailable"
    assert client.get(url).json()["draft"]["nodes"][1] == step
    assert client.post(f"{url}/publish", headers=csrf).json()["code"] == "invalid_workflow"
    step["version"] = 1
    for rules in [[], [{"kind": "boolean", "path": ["flag"], "operator": "ge", "value": True}]]:
        settings = {
            "source": {"node_key": "start", "port": "out", "path": ["body", "rows"]},
            "rules": rules,
            "match": "all",
        }
        step["settings"] = settings
        preview = client.post(f"{BASE}/preview/filter", headers=csrf, json={"settings": settings, "sample": {}})
        assert preview.status_code == 422
        draft = client.put(f"{url}/draft", headers=csrf, json={"graph": graph})
        assert draft.json()["problems"][0]["setting"] == "rules"
        assert client.post(f"{url}/publish", headers=csrf).json()["code"] == "invalid_workflow"


def test_concurrent_editors_keep_the_acknowledged_draft(client: TestClient) -> None:
    csrf = owner(client)
    workflow = client.post(BASE, json={"name": "Concurrent"}, headers=csrf).json()
    url = f"{BASE}/{workflow['id']}"
    stamp = {"expected_draft_updated_at": workflow["draft_updated_at"]}
    draft = template_graph("First")
    draft["notes"] = [{"x": 11, "y": 42, "text": "Review"}]
    saved = client.put(f"{url}/draft", json={**stamp, "graph": draft}, headers=csrf)
    assert saved.status_code == 200
    conflict = client.put(f"{url}/draft", json={**stamp, "graph": template_graph("Second")}, headers=csrf)
    assert (conflict.status_code, conflict.json()["code"]) == (409, "draft_conflict")
    assert client.get(url).json()["draft"] == draft
    assert client.post(f"{url}/publish", params=stamp, headers=csrf).status_code == 409
    assert (
        client.post(
            f"{url}/publish", params={"expected_draft_updated_at": saved.json()["updated_at"]}, headers=csrf
        ).status_code
        == 201
    )
