"""Exercise the editor's test API through routing, item processing and persisted worker output."""

from fastapi.testclient import TestClient

from tests.integration.controllers.test_workflow_runs import BASE, by_key, edge, node, run, setup, workflow


def test_rank_and_route_preserves_each_branch_and_item_origin(client: TestClient) -> None:
    csrf, runner = setup(client, [])
    rule = {"path": ["score"], "kind": "number", "operator": "ge", "value": 75}
    nodes = [
        node("start", "start"),
        node(
            "keep",
            "filter",
            source={"node_key": "start", "port": "out", "path": ["body", "rows"]},
            match="all",
            rules=[rule],
        ),
        node(
            "rank",
            "sort",
            source={"node_key": "keep", "port": "out", "path": ["items"]},
            keys=[{"kind": "number", "path": ["score"], "descending": True}],
        ),
        node(
            "route",
            "switch",
            source={"node_key": "rank", "port": "out", "path": ["items"]},
            rules=[{**rule, "value": 90, "handle": "top"}],
        ),
        node("first", "limit", source={"node_key": "route", "port": "top", "path": ["items"]}, limit=1),
        node("other", "limit", source={"node_key": "route", "port": "fallback", "path": ["items"]}, limit=1),
        node("end", "end"),
    ]
    edges = [
        edge("start", "keep"),
        edge("keep", "rank"),
        edge("rank", "route"),
        edge("route", "first", "top"),
        edge("route", "other", "fallback"),
        edge("first", "end"),
        edge("other", "end"),
    ]
    key = workflow(client, csrf, nodes, edges)
    result = run(client, csrf, key, body={"rows": [{"score": score} for score in (83, 45, 91, 99)]})
    assert result["status"] == "succeeded", result
    steps = by_key(result)
    assert set(steps["route"]["ports"]) == {"top", "fallback"}
    for name, score, index in (("first", 99, 3), ("other", 83, 0)):
        (item,) = steps[name]["outputs"]["items"]
        assert item["json"]["score"] == score
        assert item["sources"][0]["index"] == index
    assert not runner.requests
    attempts = client.get(f"{BASE}/runs/{result['id']}/attempts").json()
    assert {a["key"] for a in attempts} >= {"keep", "rank", "route", "first", "other"}


def test_pinned_snapshot_keeps_origin_and_rejects_changed_ancestors(client: TestClient) -> None:
    csrf, _ = setup(client, [])
    nodes = [
        node("start", "start"),
        node("a", "template", text="one"),
        node("b", "template", text="{{a.text}}"),
        node("c", "template", text="{{b.text}}"),
        node("end", "end"),
    ]
    edges = [edge("start", "a"), edge("a", "b"), edge("b", "c"), edge("c", "end")]
    key = workflow(client, csrf, nodes, edges)
    result = run(client, csrf, key)
    url = f"{BASE}/{key}"
    pin = f"{url}/pins/b/out"
    body = {"outputs": by_key(result)["b"]["outputs"], "source_run_id": result["id"]}
    forged = client.put(pin, json={**body, "outputs": {"text": "different"}}, headers=csrf)
    assert forged.json()["code"] == "pin_schema_mismatch"
    assert client.put(pin, json=body, headers=csrf).status_code == 204
    nodes[1]["title"] = "Renamed"
    draft = {"graph": {"version": 1, "nodes": nodes, "edges": edges}}
    assert client.put(f"{url}/draft", json=draft, headers=csrf).status_code == 200
    replay = run(client, csrf, key, mode="node", target="c")
    assert replay["origins"] == {"b": {"out": result["id"]}}
    assert by_key(replay)["c"]["outputs"]["text"] == "one"
    nodes[1]["settings"]["text"] = "two"
    saved = client.put(f"{url}/draft", json=draft, headers=csrf).json()
    request = {"mode": "node", "target": "c", "expected_draft_updated_at": saved["updated_at"]}
    assert client.post(f"{url}/test-plan", json=request, headers=csrf).json()["code"] == "pin_schema_mismatch"
