"""Draft execution with real persistence and scripted worker deliveries."""

from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from extensions.application_services import ApplicationServices
from services.workflows.run_contracts import NodeResult, WorkflowRunId
from tests.integration.controllers.test_workflow_runs import (
    BASE,
    MODEL,
    Held,
    by_key,
    confirmed,
    edge,
    node,
    run,
    setup,
    workflow,
)
from tests.integration.controllers.test_workflow_send import send_workflow, with_platform


def test_single_node_uses_private_pin_and_deduplicates_confirmations(client: TestClient) -> None:
    csrf, runner = setup(client, ["must not run"])
    nodes = [
        node("start", "start"),
        node("source", "llm", message="test", model=MODEL),
        node("show", "template", text="{{source.text}}"),
        node("end", "end"),
    ]
    edges = [edge("start", "source"), edge("source", "show"), edge("show", "end")]
    url = f"{BASE}/{workflow(client, csrf, nodes, edges)}"
    body = {"mode": "node", "target": "show", "expected_draft_updated_at": client.get(url).json()["draft_updated_at"]}
    unpinned = client.post(f"{url}/test-plan", json=body, headers=csrf).json()
    assert [(s["key"], s["source"]) for s in unpinned["steps"]] == [
        ("start", "execute"),
        ("source", "execute"),
        ("show", "execute"),
    ]
    for value in ("one", "two"):
        pinned = client.put(
            f"{url}/pins/source/out", json={"outputs": {"text": value, "token": "secret"}}, headers=csrf
        )
        assert pinned.status_code == 204, pinned.text
        if value == "two":
            stale = client.post(f"{url}/test-run", json=body, headers=csrf)
            assert stale.status_code == 409, stale.text
        plan = client.post(f"{url}/test-plan", json=body, headers=csrf).json()
        assert [(s["key"], s["source"]) for s in plan["steps"]] == [("source", "pin"), ("show", "execute")]
        body.update(plan_id=plan["plan_id"], request_id=str(uuid4()))
    first = client.post(f"{url}/test-run", json=body, headers=csrf)
    assert first.status_code == 202, first.text
    assert client.post(f"{url}/test-run", json=body, headers=csrf).json() == first.json()
    changed = client.post(f"{url}/test-run", json={**body, "target": "source"}, headers=csrf)
    assert changed.status_code == 409
    attempts = client.get(f"{BASE}/runs/{first.json()['run_id']}/attempts").json()
    assert [(a["key"], a["source"]) for a in attempts] == [("source", "pin"), ("show", "live")]
    assert attempts[0]["outputs"]["token"] == "[redacted]"
    assert attempts[1]["outputs"]["text"] == "two"
    assert not runner.requests


def test_switch_keeps_identity_and_does_not_activate_empty_branches(client: TestClient) -> None:
    csrf, _ = setup(client, [])
    rule = {"path": ["price"], "kind": "number", "operator": "ge", "value": 100}
    rules = [{**rule, "handle": "price"}, {**rule, "handle": "approval"}, {**rule, "handle": "big", "value": 200}]
    nodes = [
        node("start", "start"),
        node(
            "split",
            "switch",
            rules=rules,
            source={"node_key": "start", "port": "out", "path": ["body", "items"]},
            all_matches=True,
        ),
        node("end", "end"),
    ]
    edges = [edge("start", "split")]
    for name in ["price", "approval", "fallback", "big"]:
        nodes.append(node(name, "no_op"))
        edges.extend([edge("split", name, name), edge(name, "end")])
    result = run(client, csrf, workflow(client, csrf, nodes, edges), body={"items": [{"price": 120}, {"price": 1}]})
    assert result["status"] == "succeeded", result
    rows = by_key(result)
    assert rows["approval"]["outputs"] == rows["price"]["outputs"]
    assert rows["fallback"]["outputs"]["items"][0]["json"] == {"price": 1}
    assert rows["big"]["status"] == "skipped"


def test_wait_uses_original_deadline_across_redelivery(client: TestClient) -> None:
    csrf, _ = setup(client, [])
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    worker = services.workflow_runs
    now = worker.clock()
    deliveries = []
    steps = replace(worker.steps, clock=lambda: now, later=lambda key, seconds: deliveries.append((key, seconds)))
    worker = replace(worker, steps=steps, clock=lambda: now)
    worker.queue.worker = worker  # pyrefly: ignore[missing-attribute]
    nodes = [node("start", "start"), node("pause", "wait", seconds=20), node("end", "end")]
    url = workflow(client, csrf, nodes, [edge("start", "pause"), edge("pause", "end")])
    result = run(client, csrf, url)
    assert result["status"] == "waiting", result
    run_id = WorkflowRunId(UUID(result["id"]))
    now += timedelta(seconds=5)
    worker.advance(run_id)
    assert deliveries == [(run_id, 20), (run_id, 15)]
    now += timedelta(seconds=16)
    worker.fire_schedules()
    worker.advance(run_id)
    finished = client.get(f"{BASE}/runs/{run_id}").json()
    assert finished["status"] == "succeeded"
    assert by_key(finished)["pause"]["attempts"] == 1
    assert by_key(finished)["end"]["attempts"] == 1


def test_retry_attempts_keep_actual_error_and_output(client: TestClient) -> None:
    csrf, runner = setup(client, ["not json", '{"ok":true}'])
    nodes = [
        node("start", "start"),
        node("ask", "llm", model=MODEL, message="test", json=True, retry=1),
        node("end", "end"),
    ]
    result = run(client, csrf, workflow(client, csrf, nodes, [edge("start", "ask"), edge("ask", "end")]))
    attempts = client.get(f"{BASE}/runs/{result['id']}/attempts").json()
    calls = [a for a in attempts if a["key"] == "ask"]
    assert [(c["attempt"], c["status"], c["error_code"]) for c in calls] == [
        (1, "failed", "invalid_json"),
        (2, "succeeded", None),
    ]
    assert calls[1]["outputs"]["json"] == {"ok": True}
    assert len(runner.requests) == 2


def test_send_recovery_records_a_decision_without_dispatch(client: TestClient) -> None:
    csrf, _ = setup(client, [])
    plugin, connection, _ = with_platform(client, csrf)
    workflow_id = send_workflow(client, csrf, connection)
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    held = Held()
    worker = replace(services.workflow_runs, queue=held)
    client.app.state.services = replace(services, workflow_runs=worker)  # pyrefly: ignore[missing-attribute]
    confirmed(client, csrf, workflow_id)
    run_id = held.run_ids[0]
    record = worker.runs.load(run_id)
    assert record is not None
    worker.runs.mark_running(run_id)
    for key, result in (("start", record.start), ("summary", {"text": "Report"})):
        worker.runs.begin_node(record, key, {})
        worker.runs.finish_node(run_id, key, NodeResult(result, "out"))
    worker.runs.begin_node(record, "post", {})
    assert worker.advance(run_id)
    assert confirmed(client, csrf, workflow_id).json()["code"] == "outcome_unknown"
    endpoint = f"{BASE}/runs/{run_id}/reconcile/post"
    payload = {"decision": "retry_allowed", "reason": "No delivery recorded at provider"}
    assert client.post(endpoint, headers=csrf, json={**payload, "reason": "  "}).status_code == 422
    assert client.post(endpoint, headers=csrf, json=payload).status_code == 204
    assert not plugin.sent
    assert held.run_ids == [run_id]
    assert confirmed(client, csrf, workflow_id).status_code == 202
    assert len(held.run_ids) == 2


def test_error_trigger_only_dispatches_once_for_final_production_errors(client: TestClient) -> None:
    csrf, runner = setup(client, ["bad", '{"ok":true}', "bad", "bad"])
    edges = [edge("start", "act"), edge("act", "end")]
    source = workflow(
        client,
        csrf,
        [
            node("start", "start"),
            node("act", "llm", model=MODEL, message="private", json=True, retry=1),
            node("end", "end"),
        ],
        edges,
    )
    handler = workflow(
        client,
        csrf,
        [
            node("start", "start", error_workflow_id=source),
            node("act", "llm", model=MODEL, message="fail", json=True),
            node("end", "end"),
        ],
        edges,
    )
    sink = workflow(
        client, csrf, [node("start", "start", error_workflow_id=handler), node("end", "end")], [edge("start", "end")]
    )
    for identifier in (source, handler, sink):
        url = f"{BASE}/{identifier}"
        assert client.post(f"{url}/publish", headers=csrf).status_code == 201
        assert client.put(f"{url}/enabled", json={"enabled": True}, headers=csrf).status_code == 200
    runs = f"{BASE}/{source}/runs"
    assert client.post(runs, json={}, headers=csrf).status_code == 202
    assert client.get(f"{BASE}/{handler}/runs").json() == []
    assert run(client, csrf, source)["status"] == "failed"
    assert client.get(f"{BASE}/{handler}/runs").json() == []
    failed = client.post(runs, json={}, headers=csrf).json()["run_id"]
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    services.workflow_runs.fail_unexpectedly(WorkflowRunId(UUID(failed)))
    (event,) = client.get(f"{BASE}/{handler}/runs").json()
    assert (event["trigger"], event["status"]) == ("error", "failed")
    details = client.get(f"{BASE}/runs/{event['id']}").json()
    assert details["start"]["body"] == {
        "workflow_id": source,
        "run_id": failed,
        "code": "invalid_json",
        "node": "act",
        "link": f"/workflows/{source}/runs?run={failed}",
    }
    assert client.get(f"{BASE}/{sink}/runs").json() == []
    assert len(runner.requests) == 7
