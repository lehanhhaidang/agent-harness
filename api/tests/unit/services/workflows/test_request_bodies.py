"""What an HTTP Request step sends as its body, by version (spec W10-05, item 5)."""

import json
from types import SimpleNamespace
from typing import Any, cast

import httpx

from adapters.workflows.resource_http import GuardedResourceHttp
from enums.workflows import RunTrigger
from services.workflows.run_contracts import NewRun
from tests.unit.services.workflows.support import bench, chain, node


def sent(version: int, body: Any) -> Any:
    """The body of a request in a run whose webhook body holds a list, a number, and nothing."""
    seen: list[Any] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={})

    b = bench()
    client = SimpleNamespace(client=lambda: httpx.Client(transport=httpx.MockTransport(answer)))
    cast(Any, b.service.steps.resources).http = GuardedResourceHttp(cast(Any, client), cast(Any, client), 10_000)
    call = node("call", "http_request", url="https://a.example", method="POST", body=body) | {"version": version}
    nodes, edges = chain(node("start", "start"), call, node("end", "end", outputs=[]))
    graph = {"version": 1, "nodes": nodes, "edges": edges}
    data = {"list": [1, {"a": None}], "n": 2.5, "none": None, "text": "hi"}
    new = NewRun(b.workflow_id, 1, RunTrigger.MANUAL, graph, {"inputs": {}, "body": data}, None)
    run = b.service.runs.create(b.workspace_id, new)
    for _ in range(2):
        b.service.advance(run)
    assert b.nodes(run)["call"].status == "succeeded", b.nodes(run)["call"]
    [got] = seen
    return got


BODY = {
    "list": "{{start.body.list}}",
    "deep": [{"n": " {{start.body.n}} "}],
    "none": "{{start.body.none}}",
    "text": "{{start.body.text}}",
    "mixed": "n={{start.body.n}}",
    "fixed": 3,
}


def test_a_value_that_is_one_variable_keeps_its_type() -> None:
    assert sent(2, BODY) == {
        "list": [1, {"a": None}],
        "deep": [{"n": 2.5}],
        "none": None,
        "text": "hi",
        "mixed": "n=2.5",
        "fixed": 3,
    }


def test_version_1_still_sends_text() -> None:
    got = sent(1, {"list": "{{start.body.list}}", "n": "{{start.body.n}}"})
    assert got["n"] == "2.5"
    assert isinstance(got["list"], str)


def test_a_body_may_be_a_list() -> None:
    assert sent(2, ["{{start.body.n}}", "x"]) == [2.5, "x"]
