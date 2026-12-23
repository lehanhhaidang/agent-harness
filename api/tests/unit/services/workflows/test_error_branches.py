"""Steps that reach other systems follow their error branch, and never repeat what may already have happened."""

from collections.abc import Callable
from dataclasses import replace
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest

from adapters.workflows.resource_http import GuardedResourceHttp
from enums.workflows import NodeRunStatus, RunTrigger, WorkflowRunStatus
from services.workflows.run_contracts import NewRun, WorkflowRunId
from tests.unit.services.workflows.support import Bench, bench, chain, node

URL = "https://api.example.com/orders"


class Service:
    """A web service giving the answers in order; an exception stands for a broken connection."""

    def __init__(self, *answers: httpx.Response | Exception) -> None:
        self.answers = list(answers)
        self.calls = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        del request
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def ready(service: Callable[[httpx.Request], httpx.Response]) -> Bench:
    b = bench()
    client = SimpleNamespace(client=lambda: httpx.Client(transport=httpx.MockTransport(service)))
    cast(Any, b.service.steps.resources).http = GuardedResourceHttp(cast(Any, client), cast(Any, client), 1000)
    return b


def start(b: Bench, **settings: Any) -> WorkflowRunId:
    """A request whose failure is written into a text by its error branch."""
    text = "{{fetch.error.code}} at {{fetch.error.node}}, try {{fetch.error.attempt}}"
    nodes = [
        node("start", "start"),
        node("fetch", "http_request", url=URL, on_error="branch", **settings),
        node("say", "template", text=text),
        node("end", "end", outputs=[]),
    ]
    edges = [
        {"source": "start", "handle": "out", "target": "fetch"},
        {"source": "fetch", "handle": "out", "target": "end"},
        {"source": "fetch", "handle": "error", "target": "say"},
        {"source": "say", "handle": "out", "target": "end"},
    ]
    return b.queued(nodes, edges)


def advance(b: Bench, run: WorkflowRunId) -> None:
    """Every waiting retry comes due at once."""
    for _ in range(5):
        b.service.advance(run)


def ok() -> httpx.Response:
    return httpx.Response(200, json={"ok": True})


def without_pause(b: Bench) -> Bench:
    limits = replace(b.service.steps.limits, retry_seconds=0)
    return replace(b, service=replace(b.service, steps=replace(b.service.steps, limits=limits)))


def test_the_error_branch_gets_the_error() -> None:
    service = Service(httpx.Response(404))
    b = without_pause(ready(service))
    run = start(b, retry=2)
    advance(b, run)
    nodes = b.nodes(run)
    assert service.calls == 1, "a refusal that will not change is not tried again"
    assert nodes["say"].outputs["text"] == "http_status at fetch, try 1"
    found = b.service.runs.load(run)
    assert found is not None
    assert found.summary.status is WorkflowRunStatus.SUCCEEDED


@pytest.mark.parametrize(
    "failure",
    [httpx.Response(503), httpx.Response(429), httpx.ConnectError("down"), httpx.ReadTimeout("slow")],
    ids=["503", "429", "unreachable", "timeout"],
)
def test_reading_is_tried_again(failure: httpx.Response | Exception) -> None:
    service = Service(failure, ok())
    b = without_pause(ready(service))
    run = start(b, retry=1)
    advance(b, run)
    assert service.calls == 2
    assert b.nodes(run)["fetch"].status is NodeRunStatus.SUCCEEDED


@pytest.mark.parametrize("failure", [httpx.Response(429), httpx.ConnectError("down")], ids=["429", "unreachable"])
def test_a_write_the_service_never_took_is_tried_again(failure: httpx.Response | Exception) -> None:
    service = Service(failure, ok())
    b = without_pause(ready(service))
    run = start(b, method="POST", retry=1)
    advance(b, run)
    assert service.calls == 2
    assert b.nodes(run)["fetch"].status is NodeRunStatus.SUCCEEDED


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        (httpx.Response(503), "http_status"),
        (httpx.ReadTimeout("slow"), "tool_outcome_unknown"),
        (httpx.Response(200, text="not json"), "invalid_resource"),
    ],
    ids=["503", "timeout", "unreadable answer"],
)
def test_a_write_that_may_have_happened_is_not_repeated(failure: httpx.Response | Exception, code: str) -> None:
    service = Service(failure, ok())
    b = without_pause(ready(service))
    run = start(b, method="POST", retry=3)
    advance(b, run)
    assert service.calls == 1
    assert b.nodes(run)["fetch"].error_code == code


def test_a_list_of_writes_is_not_sent_again_after_the_first_one_worked() -> None:
    service = Service(ok(), httpx.Response(429), ok(), ok())
    b = without_pause(ready(service))
    orders = {"node_key": "start", "port": "out", "path": ["body"]}
    fetch = node("fetch", "http_request", url=URL, method="POST", retry=3, source=orders)
    nodes, edges = chain(node("start", "start", webhook=True), fetch, node("end", "end", outputs=[]))
    graph = {"version": 1, "nodes": nodes, "edges": edges}
    body = {"body": [{"id": 1}, {"id": 2}]}
    run = b.service.runs.create(b.workspace_id, NewRun(b.workflow_id, 1, RunTrigger.MANUAL, graph, body, None))
    advance(b, run)
    assert b.nodes(run)["fetch"].error_code == "http_status"
    assert service.calls == 2
