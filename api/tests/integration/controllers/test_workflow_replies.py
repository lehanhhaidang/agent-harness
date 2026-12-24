"""A webhook answered by its workflow (spec W10-08): real PostgreSQL and Redis, the run in another thread."""

import time
from dataclasses import replace
from threading import Thread
from typing import Any

from fastapi.testclient import TestClient

from extensions.application_services import ApplicationServices
from services.workflows.run_contracts import WorkflowRunId
from tests.integration.controllers.test_workflow_triggers import BASE, node, setup

WAIT = {"webhook": True, "response": "wait", "response_seconds": 20}


class Worker:
    """Runs what is queued in a thread, as a worker would."""

    def __init__(self, services: ApplicationServices) -> None:
        self.services = services
        self.threads: list[Thread] = []

    def enqueue(self, run_id: WorkflowRunId) -> None:
        self.threads.append(Thread(target=self.services.workflow_runs.advance, args=(run_id,)))
        self.threads[-1].start()


def call(client: TestClient, start: dict[str, Any], *steps: dict[str, Any], working: bool = True) -> Any:
    """Publish a workflow of `steps` and post to its webhook."""
    csrf, _ = setup(client)
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    worker = Worker(services)
    if working:
        client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
            services, workflow_runs=replace(services.workflow_runs, queue=worker)
        )
    nodes = [node("start", "start", **start), *steps]
    pairs = zip(nodes, nodes[1:], strict=False)
    graph = {
        "version": 1,
        "nodes": nodes,
        "edges": [{"source": a["key"], "handle": "out", "target": z["key"]} for a, z in pairs],
    }
    key = client.post(BASE, json={"name": "Answers"}, headers=csrf).json()["id"]
    saved = client.put(f"{BASE}/{key}/draft", json={"graph": graph}, headers=csrf).json()
    assert saved["problems"] == [], saved
    client.post(f"{BASE}/{key}/publish", headers=csrf).raise_for_status()
    client.put(f"{BASE}/{key}/enabled", json={"enabled": True}, headers=csrf).raise_for_status()
    answer = client.post(client.get(f"{BASE}/{key}/webhook").json()["path"], json={"name": "Lan", "ids": [1, 2]})
    for thread in worker.threads:
        thread.join(timeout=30)
    return answer


def test_the_caller_gets_the_answer_of_the_step(client: TestClient) -> None:
    body = {"hello": "{{start.body.name}}", "ids": "{{start.body.ids}}"}
    reply = node("reply", "respond_to_webhook", status=201, headers={"X-Kind": "greeting"}, body=body)
    began = time.monotonic()

    answer = call(client, WAIT, reply, node("end", "end"))

    assert (answer.status_code, answer.json()) == (201, {"hello": "Lan", "ids": [1, 2]})
    assert (answer.headers["x-kind"], answer.headers["x-content-type-options"]) == ("greeting", "nosniff")
    assert answer.headers["content-type"] == "application/json"
    assert time.monotonic() - began < 15, "it is woken, not timed out"


def test_text_is_never_shown_as_a_page(client: TestClient) -> None:
    html = "<script>alert(1)</script>"
    answer = call(client, WAIT, node("reply", "respond_to_webhook", respond_with="text", body=html))

    assert answer.text == html
    assert answer.headers["content-type"] == "text/plain; charset=utf-8"


def test_a_run_without_the_step_answers_with_its_outputs(client: TestClient) -> None:
    answer = call(client, WAIT, node("end", "end", outputs=[{"name": "who", "value": "{{start.body.name}}"}]))

    assert (answer.status_code, answer.json()) == (200, {"who": "Lan"})


def test_a_failed_run_does_not_say_why(client: TestClient) -> None:
    answer = call(client, WAIT, node("stop", "stop_error", code="broken", message="Inner detail"))

    assert (answer.status_code, answer.json()) == (
        500,
        {"code": "workflow_failed", "message": "The workflow failed."},
    )


def test_a_caller_is_told_when_time_is_up_and_the_run_goes_on(client: TestClient) -> None:
    answer = call(client, {**WAIT, "response_seconds": 1}, node("end", "end"), working=False)

    assert (answer.status_code, answer.json()["code"]) == (504, "response_timeout")
    run = client.get(f"{BASE}/runs/{answer.json()['run_id']}").json()
    assert run["status"] == "queued"


def test_a_webhook_that_does_not_wait_answers_as_before(client: TestClient) -> None:
    answer = call(client, {"webhook": True}, node("end", "end"))

    assert (answer.status_code, set(answer.json())) == (202, {"run_id"})
