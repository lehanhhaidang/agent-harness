"""Containers run several steps per item or round, and go on where they stopped."""

from collections.abc import Mapping
from datetime import timedelta
from itertools import starmap
from typing import Any, cast

import pytest

from domain.workflows.graph import parse
from enums.workflows import NodeRunStatus, WorkflowRunStatus
from services.workflows.run_contracts import ModelAnswer, NodeFailedError, NodeRun, WorkflowRunId
from services.workflows.testing import selected, signature
from tests.unit.services.workflows.support import Bench, WorkerDiedError, bench, node

START = node("start", "start")


class FakeModels:
    """Answers the message in capitals. Fails for messages in `refuse`; dies once at `die_at`."""

    def __init__(self, refuse: tuple[str, ...] = (), die_at: str = "") -> None:
        self.asked: list[str] = []
        self.refuse, self.die_at = refuse, die_at

    def complete(self, workspace_id: Any, model: Mapping[str, str], instructions: str, message: str) -> ModelAnswer:
        del workspace_id, model, instructions
        self.asked.append(message)
        if message == self.die_at:
            self.die_at = ""
            raise WorkerDiedError
        if message in self.refuse:
            raise NodeFailedError("model_unavailable", retryable=False)
        return ModelAnswer(message.upper(), 2, 1)


def inside(container: str, *nodes: dict[str, Any]) -> list[dict[str, Any]]:
    return [{**item, "parent": container} for item in nodes]


def edge(source: str, target: str, handle: str = "out") -> dict[str, str]:
    return {"source": source, "handle": handle, "target": target}


def llm(key: str, message: str, **settings: Any) -> dict[str, Any]:
    return node(key, "llm", model={"provider": "p", "model": "m"}, message=message, **settings)


def each(**settings: Any) -> dict[str, Any]:
    return {**node("each", "for_each", list="{{list.text}}", **settings), "version": 2}


def pipeline(container: dict[str, Any], *steps: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    key = container["key"]
    nodes = [START, node("list", "template", text='["a", "b", "c"]'), container, *inside(key, *steps)]
    names = [step["key"] for step in steps]
    edges = [edge("start", "list"), edge("list", key), *starmap(edge, zip(names, names[1:], strict=False))]
    return nodes, edges


def run(b: Bench, graph: tuple[list[dict[str, Any]], list[dict[str, Any]]]) -> tuple[WorkflowRunId, dict[str, NodeRun]]:
    run_id = b.queued(*graph)
    b.service.advance(run_id)
    return run_id, b.nodes(run_id)


def status(b: Bench, run_id: WorkflowRunId) -> WorkflowRunStatus:
    record = b.service.runs.load(run_id)
    assert record is not None
    return record.summary.status


def test_each_item_goes_through_every_step() -> None:
    models = FakeModels()
    b = bench(models=models)
    steps = (llm("ask", "{{item}}{{index}}"), node("wrap", "template", text="<{{ask.text}}>"))
    run_id, nodes = run(b, pipeline(each(), *steps))

    assert status(b, run_id) is WorkflowRunStatus.SUCCEEDED
    assert nodes["each"].outputs["results"] == ["<A0>", "<B1>", "<C2>"]
    assert nodes["each:1:ask"].outputs["text"] == "B1"
    assert (nodes["each:2:ask"].input_tokens, nodes["each"].input_tokens) == (2, 0)


def test_the_output_setting_chooses_what_an_item_adds() -> None:
    b = bench(models=FakeModels())
    steps = (llm("ask", "{{item}}"), node("wrap", "template", text="ignored"))
    _, nodes = run(b, pipeline(each(output="{{item}}={{ask.text}}"), *steps))
    assert nodes["each"].outputs["results"] == ["a=A", "b=B", "c=C"]


def test_a_branch_inside_an_item_skips_only_there() -> None:
    b = bench(models=FakeModels())
    check = node("check", "condition", match="all", rules=[{"left": "{{item}}", "operator": "equals", "right": "b"}])
    nodes, edges = pipeline(each(), check)
    nodes += inside("each", node("yes", "template", text="yes"), node("no", "template", text="no"))
    edges += [edge("check", "yes", "true"), edge("check", "no", "false")]
    _, found = run(b, (nodes, edges))
    assert found["each"].outputs["results"] == ["no", "yes", "no"]
    assert found["each:0:yes"].status is NodeRunStatus.SKIPPED


@pytest.mark.parametrize(
    ("settings", "ends", "results"),
    [
        ({}, WorkflowRunStatus.FAILED, None),
        ({"on_failure": "skip"}, WorkflowRunStatus.SUCCEEDED, ["A", "C"]),
        ({"on_error": "branch"}, WorkflowRunStatus.SUCCEEDED, None),
    ],
)
def test_a_failing_item(settings: dict[str, Any], ends: WorkflowRunStatus, results: list[str] | None) -> None:
    models = FakeModels(refuse=("b",))
    b = bench(models=models)
    run_id, nodes = run(b, pipeline(each(**settings), llm("ask", "{{item}}")))
    assert status(b, run_id) is ends
    assert nodes["each"].outputs.get("results") == results
    assert nodes["each"].outputs["items"][1] == {"index": 1, "status": "failed", "error": "model_unavailable"}
    assert len(models.asked) == (3 if settings.get("on_failure") else 2)


def test_a_worker_taking_over_goes_on_at_the_open_step() -> None:
    models = FakeModels(die_at="B!")
    b = bench(models=models)
    run_id = b.queued(*pipeline(each(), llm("first", "{{item}}"), llm("second", "{{first.text}}!")))
    with pytest.raises(WorkerDiedError):
        b.service.advance(run_id)
    b.service.advance(run_id)
    assert models.asked == ["a", "A!", "b", "B!", "B!", "c", "C!"]
    assert b.nodes(run_id)["each"].outputs["results"] == ["A!", "B!", "C!"]


def test_a_step_that_waits_makes_the_run_wait_and_go_on() -> None:
    b = bench(models=FakeModels(), later=lambda *_: None)
    run_id, nodes = run(b, pipeline(each(), node("pause", "wait", seconds=60), llm("ask", "{{item}}")))
    assert status(b, run_id) is WorkflowRunStatus.WAITING
    assert nodes["each"].outputs["items"] == [{"index": 0, "status": "waiting"}]

    start = b.service.clock()
    for minute in (2, 4, 6):
        now = start + timedelta(minutes=minute)
        object.__setattr__(b.service, "clock", lambda now=now: now)
        object.__setattr__(b.service.steps, "clock", lambda now=now: now)
        assert b.service.runs.due(now, 10) == [run_id]
        b.service.advance(run_id)
    assert status(b, run_id) is WorkflowRunStatus.SUCCEEDED
    assert b.nodes(run_id)["each"].outputs["results"] == ["A", "B", "C"]


def loop(until: str, **settings: Any) -> dict[str, Any]:
    rules = {"match": "all", "rules": [{"left": "{{result.text}}", "operator": "equals", "right": until}]}
    return {**node("again", "loop", until=rules, wait_seconds=0, **settings), "version": 2}


def test_rounds_repeat_until_the_condition_holds() -> None:
    b = bench(models=FakeModels())
    steps = (llm("ask", "r{{round}}"), node("wrap", "template", text="{{ask.text}}!"))
    _, nodes = run(b, pipeline(loop("R3!"), *steps))
    assert nodes["again"].outputs == {"result": {"text": "R3!"}, "rounds": 3}

    b = bench(models=FakeModels())
    run_id, nodes = run(b, pipeline(loop("never", max_rounds=2), *steps))
    assert (status(b, run_id), nodes["again"].error_code) == (WorkflowRunStatus.FAILED, "loop_limit_reached")


def test_a_pause_between_rounds_survives_a_lost_timer() -> None:
    lost: list[float] = []
    b = bench(models=FakeModels(), later=lambda _, seconds: lost.append(seconds))
    container = loop("R2")
    container["settings"]["wait_seconds"] = 60
    run_id, nodes = run(b, pipeline(container, llm("ask", "r{{round}}")))
    assert (status(b, run_id), lost, nodes["again"].outputs["round"]) == (WorkflowRunStatus.WAITING, [60], 2)
    later = b.service.clock() + timedelta(minutes=2)
    object.__setattr__(b.service, "clock", lambda: later)
    assert b.service.runs.due(later, 10) == [run_id]
    b.service.advance(run_id)
    assert b.nodes(run_id)["again"].outputs["rounds"] == 2


def test_stopping_a_run_inside_a_container_ends_it() -> None:
    b = bench(models=FakeModels())
    run_id = b.queued(*pipeline(each(), llm("ask", "{{item}}")))
    complete = cast(Any, b.service.steps.models).complete

    def stop_first(*args: Any) -> ModelAnswer:
        b.service.runs.request_stop(b.workspace_id, run_id)
        return complete(*args)

    cast(Any, b.service.steps.models).complete = stop_first
    b.service.advance(run_id)
    assert status(b, run_id) is WorkflowRunStatus.STOPPED
    assert "each:1:ask" not in b.nodes(run_id)


def test_tests_see_a_container_as_one_step() -> None:
    nodes, edges = pipeline(each(), llm("ask", "{{item}}"))
    graph = parse({"version": 1, "nodes": nodes, "edges": edges}, 50)
    changed = [{**n, "settings": {**n["settings"], "message": "x"}} if n["key"] == "ask" else n for n in nodes]
    other = parse({"version": 1, "nodes": changed, "edges": edges}, 50)
    assert signature(graph, graph.by_key["each"]) != signature(other, other.by_key["each"])
    assert signature(graph, graph.by_key["list"]) == signature(other, other.by_key["list"])
    kept = selected(graph, {"execute": ["each"], "mocks": {"list": {}}})
    assert set(kept.by_key) == {"list", "each", "ask"}
