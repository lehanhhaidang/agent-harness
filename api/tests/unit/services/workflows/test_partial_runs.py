"""Testing one step of a draft runs only what is missing before it (phase W3)."""

from dataclasses import replace
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import pytest

from domain.workflows.graph import Graph, Node, parse
from domain.workflows.nodes import REGISTRY, handles
from enums.workflows import Effect, NodeRunStatus, NodeType, WorkflowRunStatus
from libs.clock import utcnow
from services.workflows import testing
from services.workflows.run_contracts import RunLimits, WorkflowRunId
from services.workflows.testing import DraftTest, Mode, Plan, Planner, Source, TestProblemError
from tests.unit.services.workflows.support import Bench, bench, chain, node

START, END = node("start", "start"), node("end", "end", outputs=[])
FETCH = node("fetch", "http_request", url="https://x.test/orders")


def big(value: int = 100) -> dict[str, Any]:
    rule = {"kind": "number", "path": ["status"], "operator": "ge", "value": value}
    source = {"node_key": "fetch", "port": "out", "path": ["items"]}
    return node("big", "filter", source=source, match="all", rules=[rule])


class Editor:
    """An admin who edits one draft and tests it."""

    def __init__(self, b: Bench, nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> None:
        self.bench, self.saved_at = b, utcnow()
        self.draw(nodes, edges)
        self.sign_in()

    def sign_in(self) -> None:
        self.caller = cast(Any, SimpleNamespace(workspace_id=self.bench.workspace_id, account_id=uuid4()))

    def draw(self, nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> None:
        self.saved_at = utcnow()
        record = SimpleNamespace(draft={"version": 1, "nodes": nodes, "edges": edges}, draft_updated_at=self.saved_at)
        workflows = SimpleNamespace(get=lambda *_: record, error_handlers=lambda *_: [], due=lambda *_: [])
        self.service = replace(self.bench.service, workflows=cast(Any, workflows))

    def request(self, target: str | None = None, **extra: Any) -> DraftTest:
        mode = Mode.NODE if target else Mode.WORKFLOW
        return DraftTest(mode=mode, target=target, expected_draft_updated_at=self.saved_at, **extra)

    def plan(self, target: str | None = None, **extra: Any) -> Plan:
        return self.service.prepare(self.caller, self.bench.workflow_id, self.request(target, **extra))[0]

    def test(self, target: str | None = None, **extra: Any) -> WorkflowRunId:
        plan = self.plan(target, **extra)
        request = self.request(target, plan_id=plan.plan_id, confirm_actions=True, **extra)
        run = self.service.test_run(self.caller, self.bench.workflow_id, request)
        self.service.advance(run)
        return run


def sources(plan: Plan) -> dict[str, str]:
    return {step.key: step.source.value for step in plan.steps}


def test_a_step_never_tested_runs_what_comes_before_it_and_nothing_after() -> None:
    e = Editor(bench(), *chain(START, FETCH, big(), END))
    run = e.test("big")
    assert e.bench.nodes(run).keys() == {"start", "fetch", "big"}
    assert len(e.bench.http.calls) == 1


def test_changing_a_filter_does_not_call_the_service_again() -> None:
    e = Editor(bench(), *chain(START, FETCH, big(), END))
    first = e.test()
    e.draw(*chain(START, FETCH, big(500), END))

    plan = e.plan("big")
    run = e.test("big")

    assert sources(plan) == {"fetch": "previous", "big": "execute"}
    assert (plan.steps[0].run_id, plan.needs_confirmation) == (first, False)
    assert len(e.bench.http.calls) == 1
    big_run = e.bench.nodes(run)["big"]
    assert (big_run.status, big_run.outputs["received"], big_run.outputs["kept"]) == (NodeRunStatus.SUCCEEDED, 1, 0)


def test_a_result_older_than_its_input_is_not_used() -> None:
    show = node("show", "template", text="{{big.kept}}")
    e = Editor(bench(), *chain(START, FETCH, big(), show, END))
    e.test()
    e.test("fetch")
    assert sources(e.plan("show")) == {"fetch": "previous", "big": "execute", "show": "execute"}


def test_changing_a_step_drops_it_and_everything_after_it() -> None:
    show = node("show", "template", text="{{big.kept}}")
    e = Editor(bench(), *chain(START, FETCH, big(), show, END))
    e.test()
    e.draw(*chain(START, {**FETCH, "settings": {"url": "https://y.test"}}, big(), show, END))
    assert sources(e.plan("show")) == {"start": "previous", "fetch": "execute", "big": "execute", "show": "execute"}


def test_moving_or_renaming_a_step_keeps_its_result() -> None:
    e = Editor(bench(), *chain(START, FETCH, big(), END))
    e.test()
    e.draw(*chain(START, {**FETCH, "title": "Orders", "position": {"x": 9, "y": 9}}, big(), END))
    assert sources(e.plan("big"))["fetch"] == "previous"


def test_new_start_input_and_fresh_both_run_everything() -> None:
    e = Editor(bench(), *chain(START, FETCH, big(), END))
    e.test()
    for extra in ({"fresh": True}, {"body": {"a": 1}}):
        assert set(sources(e.plan("big", **extra)).values()) == {"execute"}


def test_another_admin_does_not_get_these_results() -> None:
    e = Editor(bench(), *chain(START, FETCH, big(), END))
    e.test()
    e.sign_in()
    assert sources(e.plan("big"))["fetch"] == "execute"


def test_a_result_made_from_a_sample_is_not_used_later() -> None:
    e = Editor(bench(), *chain(START, FETCH, big(), node("show", "template", text="{{big.kept}}"), END))
    e.test("big", samples={"fetch": {"items": []}})
    assert e.bench.http.calls == []
    assert sources(e.plan("show"))["big"] == "execute"


def test_a_write_fed_with_test_data_runs_once_confirmed() -> None:
    post = node("post", "http_request", url="https://x.test/{{fetch.items}}", method="POST")
    e = Editor(bench(), *chain(START, FETCH, post, END))
    samples = {"fetch": {"items": []}}
    plan = e.plan("post", samples=samples)
    assert (plan.needs_confirmation, plan.writes()) == (True, ["post"])

    unconfirmed = e.request("post", samples=samples, plan_id=plan.plan_id)
    with pytest.raises(TestProblemError, match="confirmation_required"):
        e.service.test_run(e.caller, e.bench.workflow_id, unconfirmed)
    e.test("post", samples=samples)
    assert [method for method, _ in e.bench.http.calls] == ["POST"]


def test_a_write_already_done_is_not_done_again_for_a_later_step() -> None:
    post = node("post", "http_request", url="https://x.test", method="POST")
    e = Editor(bench(), *chain(START, post, node("show", "template", text="ok"), END))
    e.test()
    plan = e.plan("show")
    assert (sources(plan)["post"], plan.needs_confirmation) == ("previous", False)


def test_a_branch_not_taken_stays_not_taken() -> None:
    check = node("check", "condition", match="all", rules=[{"left": "a", "operator": "equals", "right": "a"}])
    yes, no = node("yes", "template", text="yes"), node("no", "template", text="no")
    join = node("join", "template", text="done")
    edges = [
        {"source": "start", "handle": "out", "target": "check"},
        {"source": "check", "handle": "true", "target": "yes"},
        {"source": "check", "handle": "false", "target": "no"},
        {"source": "yes", "handle": "out", "target": "join"},
        {"source": "no", "handle": "out", "target": "join"},
        {"source": "join", "handle": "out", "target": "end"},
    ]
    e = Editor(bench(), [START, check, yes, no, join, END], edges)
    e.test()

    after = e.bench.nodes(e.test("join"))
    assert (after["no"].status, after["join"].status) == (NodeRunStatus.SKIPPED, NodeRunStatus.SUCCEEDED)
    assert e.bench.nodes(e.test("no"))["no"].status is NodeRunStatus.SKIPPED


def test_a_simulated_error_takes_the_error_branch() -> None:
    ask = node("ask", "llm", model={"provider": "p", "model": "m"}, message="Hi", on_error="branch")
    show = node("show", "template", text="{{ask.error.code}}")
    edges = [
        {"source": "start", "handle": "out", "target": "ask"},
        {"source": "ask", "handle": "error", "target": "show"},
        {"source": "show", "handle": "out", "target": "end"},
    ]
    e = Editor(bench(), [START, ask, show, END], edges)
    run = e.test("show", samples={"ask": {"error": {"code": "rate_limited"}}})
    assert e.bench.nodes(run)["show"].outputs["text"] == "rate_limited"


def test_the_target_runs_even_when_it_is_pinned() -> None:
    e = Editor(bench(), *chain(START, FETCH, big(), END))
    stamp = testing.signature(graph_of(e), graph_of(e).by_key["fetch"])
    pin = testing.Pin("fetch", "out", stamp, {"items": []}, utcnow())
    planner = Planner(graph_of(e), e.service.steps.limits, utcnow(), uuid4(), uuid4())
    assert planner.plan(e.request("fetch"), [pin], {})[0].keys(Source.PIN) == []
    assert planner.plan(e.request("big"), [pin], {})[0].keys(Source.PIN) == ["fetch"]


def graph_of(e: Editor) -> Graph:
    return parse(e.service.workflows.get(e.bench.workspace_id, e.bench.workflow_id).draft, 50)


def test_a_changed_result_makes_the_plan_stale() -> None:
    e = Editor(bench(), *chain(START, FETCH, big(), END))
    e.test()
    old = e.plan("big")
    e.test("fetch")
    with pytest.raises(TestProblemError, match="test_plan_stale"):
        e.service.test_run(e.caller, e.bench.workflow_id, e.request("big", plan_id=old.plan_id))


@pytest.mark.parametrize("key", [k for k in REGISTRY if k[0] is not NodeType.START], ids=lambda k: f"{k[0]}-{k[1]}")
def test_every_step_can_be_tested_after_a_step_with_data(
    key: tuple[NodeType, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whether settings are complete is not the question here, so that check is off."""
    monkeypatch.setattr(testing, "node_problems", lambda _: [])
    kind, version = key
    ports = REGISTRY[key].input_ports
    raw = [START, FETCH, {**node("target", kind.value), "version": version}, END]
    if REGISTRY[key].container:
        raw.append({**node("inside", "template"), "parent": "target"})
    edges = [{"source": "start", "handle": "out", "target": "fetch"}]
    edges += [{"source": "fetch", "handle": "out", "target": "target", "target_port": port} for port in ports]
    out = sorted(handles(Node("target", kind, "", {}, {}, version)))
    edges.append({"source": "target" if out else "fetch", "handle": out[0] if out else "out", "target": "end"})
    graph = parse({"version": 1, "nodes": raw, "edges": edges}, 50)
    limits = RunLimits(max_items=50, max_working_seconds=60, max_queued=1)
    request = DraftTest(
        mode=Mode.NODE, target="target", samples={"fetch": {"items": []}}, expected_draft_updated_at=utcnow()
    )
    plan, _ = Planner(graph, limits, utcnow(), uuid4(), uuid4()).plan(request, [], {})
    assert sources(plan) == {"fetch": "sample", "target": "execute"}
    assert plan.needs_confirmation is (REGISTRY[key].effect_of({}) is Effect.WRITE)


def test_a_partial_run_ends_well() -> None:
    e = Editor(bench(), *chain(START, FETCH, big(), END))
    run = e.service.runs.load(e.test("big"))
    assert run is not None
    assert run.summary.status is WorkflowRunStatus.SUCCEEDED
