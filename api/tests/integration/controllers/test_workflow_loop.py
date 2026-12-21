"""The Loop step end to end (spec P4-10): real PostgreSQL and Redis, a scripted model, inline workers."""

from dataclasses import replace
from uuid import uuid4

from fastapi.testclient import TestClient

from extensions.application_services import ApplicationServices
from services.workflows.run_contracts import WorkflowRunId
from tests.integration.controllers.test_workflow_runs import BASE, MODEL, by_key, edge, node, setup

DUE: list[WorkflowRunId] = []
WAITS: list[float] = []


def with_timer(client: TestClient) -> None:
    """A wait between rounds is due at once; `run` continues the run once the worker let go of it."""
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    DUE.clear()
    WAITS.clear()

    def later(run_id: WorkflowRunId, seconds: float) -> None:
        WAITS.append(seconds)
        DUE.append(run_id)

    worker = services.workflow_runs
    worker = replace(worker, steps=replace(worker.steps, later=later))
    worker.queue.worker = worker  # pyrefly: ignore[missing-attribute]
    client.app.state.services = replace(services, workflow_runs=worker)  # pyrefly: ignore[missing-attribute]


def loop_workflow(client: TestClient, csrf: dict[str, str], **loop: object) -> str:
    settings = {
        "step": {"type": "llm", "settings": {"model": MODEL, "message": "Status? round {{round}}"}},
        "until": {"rules": [{"left": "{{result.text}}", "operator": "equals", "right": "finished"}]},
        "wait_seconds": 30,
        "max_rounds": 5,
    } | loop
    nodes = [
        node("start", "start"),
        node("poll", "loop", **settings),
        node("end", "end", outputs=[{"name": "rounds", "value": "{{poll.rounds}}"}]),
    ]
    edges = [edge("start", "poll"), edge("poll", "end")]
    created = client.post(BASE, json={"name": f"Loop {uuid4().hex[:6]}"}, headers=csrf).json()
    saved = client.put(
        f"{BASE}/{created['id']}/draft", json={"graph": {"version": 1, "nodes": nodes, "edges": edges}}, headers=csrf
    )
    assert saved.json()["problems"] == [], saved.json()
    return created["id"]


def run(client: TestClient, csrf: dict[str, str], workflow_id: str) -> dict:
    started = client.post(f"{BASE}/{workflow_id}/runs", json={"test": True}, headers=csrf)
    assert started.status_code == 202, started.text
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    while DUE:
        services.workflow_runs.advance(DUE.pop(0))
    return client.get(f"{BASE}/runs/{started.json()['run_id']}").json()


def test_the_step_repeats_until_the_condition_holds(client: TestClient) -> None:
    csrf, model = setup(client, ["running", "running", "finished"])
    with_timer(client)

    result = run(client, csrf, loop_workflow(client, csrf))

    assert result["status"] == "succeeded", result
    poll = by_key(result)["poll"]["outputs"]
    assert (poll["rounds"], poll["result"]["text"], WAITS) == (3, "finished", [30, 30])
    assert result["outputs"] == {"rounds": 3}
    assert [r.question for r in model.requests] == [f"Status? round {n}" for n in (1, 2, 3)]


def test_the_limit_fails_the_node_or_lets_the_run_go_on(client: TestClient) -> None:
    csrf, _ = setup(client, ["running"])
    with_timer(client)

    failed = run(client, csrf, loop_workflow(client, csrf, max_rounds=2))
    went_on = run(client, csrf, loop_workflow(client, csrf, max_rounds=2, on_limit="continue", wait_seconds=0))

    assert (failed["status"], by_key(failed)["poll"]["error_code"]) == ("failed", "loop_limit_reached")
    assert went_on["status"] == "succeeded"
    assert by_key(went_on)["poll"]["outputs"]["limit_reached"] is True
