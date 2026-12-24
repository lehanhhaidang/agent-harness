"""A webhook that waits for its answer (spec W10-08)."""

import asyncio
from collections.abc import Callable
from typing import Any
from uuid import uuid4

import pytest

from domain.workflows.graph import parse
from domain.workflows.nodes import node_problems, settings_problems
from enums.workflows import NodeType, RunTrigger, WorkflowRunStatus
from services.workflows.replies import Reply, wait_for_reply
from services.workflows.run_contracts import NewRun, WorkflowRunId
from tests.unit.services.workflows.support import Bench, bench, node
from tests.unit.services.workflows.test_containers import edge

END = node("end", "end", outputs=[{"name": "total", "value": "{{start.body.n}}"}])
WAITING = node("start", "start", webhook=True, response="wait")


def respond(key: str = "reply", **settings: Any) -> dict[str, Any]:
    return node(key, "respond_to_webhook", **settings)


def called(b: Bench, *steps: dict[str, Any]) -> WorkflowRunId:
    nodes = [WAITING, *steps]
    edges = [edge(a["key"], z["key"]) for a, z in zip(nodes, nodes[1:], strict=False)]
    graph = {"version": 1, "nodes": nodes, "edges": edges}
    start = {"inputs": {}, "body": {"n": 2, "name": "Lan", "break": "a\r\nSet-Cookie: x=1"}}
    new = NewRun(b.workflow_id, 1, RunTrigger.WEBHOOK, graph, start, None, {"awaited": True})
    return b.service.runs.create(b.workspace_id, new)


def answer(b: Bench, *steps: dict[str, Any]) -> Reply | None:
    run_id = called(b, *steps)
    assert b.service.webhook_reply(run_id) is None
    b.service.advance(run_id)
    return b.service.webhook_reply(run_id)


def status_of(b: Bench, run_id: WorkflowRunId) -> tuple[WorkflowRunStatus, str | None]:
    run = b.service.runs.load(run_id)
    assert run is not None
    return run.summary.status, run.summary.error_code


def test_the_step_answers_with_typed_json() -> None:
    step = respond(status=201, headers={"X-Name": "{{start.body.name}}"}, body={"n": "{{start.body.n}}", "ok": True})

    assert answer(bench(), step, END) == Reply(201, {"X-Name": "Lan"}, "json", {"n": 2, "ok": True})


def test_text_and_empty_answers() -> None:
    assert answer(bench(), respond(respond_with="text", body="Hi {{start.body.name}}")) == Reply(
        200, {}, "text", "Hi Lan"
    )
    assert answer(bench(), respond(respond_with="empty", status=204, body="ignored")) == Reply(204, {}, "empty", None)


def test_the_caller_is_answered_before_the_run_goes_on() -> None:
    told: list[WorkflowRunId] = []
    b = bench(woken=told.append, later=lambda *_: None)
    run_id = called(b, respond(body={}), node("wait", "wait", seconds=3600))

    b.service.advance(run_id)

    assert told == [run_id]
    assert status_of(b, run_id)[0] is WorkflowRunStatus.WAITING
    assert b.service.webhook_reply(run_id) == Reply(200, {}, "json", {})


def test_a_run_that_never_answers_gives_its_outputs() -> None:
    told: list[WorkflowRunId] = []
    b = bench(woken=told.append)

    reply = answer(b, END)

    assert reply is not None
    assert (reply.status, set(reply.body)) == (200, {"total"})
    assert told, "the end of the run wakes the caller too"


def test_a_failed_run_says_only_that_it_failed() -> None:
    reply = answer(bench(), node("stop", "stop_error", code="secret_code", message="Inner detail"))

    assert reply is not None
    assert (reply.status, reply.body["code"]) == (500, "workflow_failed")
    assert "nner" not in str(reply.body)


def test_the_first_answer_wins() -> None:
    b = bench()
    run_id = called(b, respond("one", body={"a": 1}), respond("two", body={"a": 2}))

    b.service.advance(run_id)

    assert b.service.webhook_reply(run_id) == Reply(200, {}, "json", {"a": 1})
    assert status_of(b, run_id) == (WorkflowRunStatus.FAILED, "multiple_responses")


def test_the_same_step_may_answer_again_after_a_crash() -> None:
    b = bench()
    run_id = called(b)
    first, second = Reply(200, {}, "json", {"a": 1}), Reply(200, {}, "json", {"a": 2})

    assert b.service.runs.reply(run_id, "one", first)
    assert b.service.runs.reply(run_id, "one", second)
    assert not b.service.runs.reply(run_id, "two", second)
    assert b.service.webhook_reply(run_id) == first


def test_a_line_break_cannot_add_a_header() -> None:
    b = bench()
    run_id = called(b, respond(headers={"X-Name": "{{start.body.break}}"}, body={}))

    b.service.advance(run_id)

    assert status_of(b, run_id) == (WorkflowRunStatus.FAILED, "invalid_header")


@pytest.mark.parametrize(
    "name",
    ["Set-Cookie", "location", "Content-Type", "Content-Security-Policy", "Clear-Site-Data", "Refresh", "a b", ""],
)
def test_headers_that_act_on_the_admin_pages_are_refused(name: str) -> None:
    assert list(settings_problems(NodeType.RESPOND_TO_WEBHOOK, {"headers": {name: "x"}})) == ["headers"]


@pytest.mark.parametrize(
    ("settings", "problem"),
    [
        ({}, []),
        ({"status": 199}, ["status"]),
        ({"status": "200"}, ["status"]),
        ({"respond_with": "html"}, ["respond_with"]),
        ({"respond_with": "text", "body": {"a": 1}}, ["body"]),
        ({"headers": {"X-Request-Id": "1", "Access-Control-Allow-Origin": "*"}}, []),
    ],
)
def test_settings(settings: dict[str, Any], problem: list[str]) -> None:
    assert list(settings_problems(NodeType.RESPOND_TO_WEBHOOK, settings)) == problem


@pytest.mark.parametrize(
    ("start", "codes"),
    [
        ({"webhook": True, "response": "wait"}, []),
        ({"webhook": True, "response": "wait", "response_seconds": 120}, []),
        ({"webhook": True}, ["needs_waiting_webhook"]),
        ({"response": "wait"}, ["needs_waiting_webhook"]),
        ({"webhook": True, "response": "later"}, ["setting_invalid", "needs_waiting_webhook"]),
        ({"webhook": True, "response": "wait", "response_seconds": 121}, ["setting_invalid"]),
    ],
)
def test_the_step_needs_a_webhook_that_waits(start: dict[str, Any], codes: list[str]) -> None:
    graph = {"version": 1, "nodes": [node("start", "start", **start), respond()], "edges": [edge("start", "reply")]}

    assert [problem.code for problem in node_problems(parse(graph, 10))] == codes


class Signal:
    """Wakes at once, or never, noting how long it was asked to wait."""

    def __init__(self, on_wait: Callable[[], None] = lambda: None) -> None:
        self.waits: list[float] = []
        self.on_wait = on_wait

    async def wait(self, run_id: WorkflowRunId, seconds: float) -> None:
        del run_id
        self.waits.append(seconds)
        self.on_wait()


def test_waiting_ends_with_the_answer_or_when_time_is_up() -> None:
    run_id, now, found = WorkflowRunId(uuid4()), [0.0], [None, None, Reply(200, {}, "json", {})]
    signal = Signal(lambda: now.__setitem__(0, now[0] + 4))

    def wait(read: Callable[[WorkflowRunId], Reply | None], seconds: int) -> Reply | None:
        return asyncio.run(wait_for_reply(read, signal, run_id, seconds, clock=lambda: now[0]))

    assert wait(lambda _: found.pop(0), 30) == Reply(200, {}, "json", {})
    now[0], signal.waits = 0.0, []
    assert wait(lambda _: None, 9) is None
    assert signal.waits == [5, 5, 1], "it looks again every few seconds, and never waits past the limit"
