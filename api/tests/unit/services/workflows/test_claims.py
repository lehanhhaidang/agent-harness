"""An item a run claimed is held from later runs, and comes back when the run ended without acting outside."""

from typing import Any, cast

import pytest

from domain.workflows.graph import parse
from enums.workflows import NodeRunStatus, RunTrigger, WorkflowRunStatus
from repositories.workflows.resource_repository import SqlResourceStore
from services.workflows.claims import may_have_acted
from services.workflows.run_contracts import (
    NodeFailedError,
    NodeState,
    RunFilter,
    SendDraft,
    SendLaterError,
    WorkflowRunId,
)
from tests.unit.services.workflows.support import Bench, WorkerDiedError, bench, node
from tests.unit.services.workflows.test_containers import FakeModels, edge, llm, pipeline

START = node("start", "start")
FETCH = node("fetch", "http_request", url="https://api.example.com/price")
DEDUPE = node(
    "dedupe",
    "remove_duplicates",
    source={"node_key": "fetch", "port": "out", "path": ["items"]},
    keys=[["status"]],
    persistent=True,
)
SEND = node("send", "send", connection_id="c", chat="@news", message="abc")
ORDER = node("order", "http_request", url="https://api.example.com/orders", method="POST")
BREAK = node("break", "stop_error", code="broken", message="No.")


class FakeChannels:
    """One message per character of the text. Raises `failures` by message, in order; None is a success."""

    def __init__(self, *failures: Exception | None) -> None:
        self.failures = list(failures)
        self.sent: list[str] = []

    def compose(self, workspace_id: Any, connection_id: str, draft: SendDraft) -> list[str]:
        del workspace_id, connection_id
        return list(draft.text)

    def replace(self, workspace_id: Any, connection_id: str, chat: str, message_id: str, draft: SendDraft) -> None:
        raise NotImplementedError

    def send(self, workspace_id: Any, connection_id: str, chat: str, message: str) -> str:
        del workspace_id, connection_id, chat
        failure = self.failures.pop(0) if self.failures else None
        if failure:
            raise failure
        self.sent.append(message)
        return str(len(self.sent))


def watching(channels: FakeChannels | None = None, **tools: Any) -> Bench:
    return bench(channels=channels or FakeChannels(), **tools)


def start(b: Bench, *steps: dict[str, Any]) -> WorkflowRunId:
    """A scheduled run that claims one item, then goes through `steps`."""
    nodes = [START, FETCH, DEDUPE, *steps]
    edges = [edge(a["key"], z["key"]) for a, z in zip(nodes, nodes[1:], strict=False)]
    run_id = b.queued(nodes, edges, trigger=RunTrigger.SCHEDULE)
    b.service.advance(run_id)
    return run_id


def claims(b: Bench) -> list[str]:
    return [c.state for c in SqlResourceStore(b.sessions).claims(b.workspace_id, b.workflow_id)]


def new_items(b: Bench) -> int:
    """How many items a later run still gets."""
    return b.nodes(start(b))["dedupe"].outputs["count"]


def ended(b: Bench, run_id: WorkflowRunId) -> WorkflowRunStatus:
    record = b.service.runs.load(run_id)
    assert record is not None
    return record.summary.status


def test_a_key_stays_with_the_run_that_claimed_it() -> None:
    b = bench()
    first, second = (b.queued([START], [], trigger=RunTrigger.SCHEDULE) for _ in range(2))
    claim = cast(Any, b.service.steps.resources).claim

    assert claim(b.workspace_id, first, "dedupe", "a")
    assert claim(b.workspace_id, first, "dedupe", "a"), "the step ran again after a crash"
    assert not claim(b.workspace_id, second, "dedupe", "a")

    b.service.runs.finish(first, WorkflowRunStatus.SUCCEEDED, {})
    assert not claim(b.workspace_id, second, "dedupe", "a")


def test_a_run_that_succeeded_keeps_its_items() -> None:
    b = watching()

    assert ended(b, start(b, SEND)) is WorkflowRunStatus.SUCCEEDED
    assert (claims(b), new_items(b)) == (["confirmed"], 0)


def test_items_come_back_when_the_run_failed_before_sending() -> None:
    b = watching(models=FakeModels(refuse=("sum up",)))

    assert ended(b, start(b, llm("ai", "sum up"), SEND)) is WorkflowRunStatus.FAILED
    assert (claims(b), new_items(b)) == ([], 1)


def test_items_do_not_come_back_when_a_step_after_the_message_failed() -> None:
    b = watching()

    assert ended(b, start(b, SEND, BREAK)) is WorkflowRunStatus.FAILED
    assert (claims(b), new_items(b)) == (["uncertain"], 0)


@pytest.mark.parametrize(
    ("failures", "expected"),
    [
        ([NodeFailedError("delivery_outcome_unknown")], ["uncertain"]),
        ([NodeFailedError("send_refused")], []),
        ([NodeFailedError("connection_broken")], []),
        ([SendLaterError("down")], []),
        ([None, NodeFailedError("send_refused")], ["uncertain"]),
        ([None, SendLaterError("down")], ["uncertain"]),
    ],
)
def test_a_failed_message_releases_only_when_no_part_arrived(
    failures: list[Exception | None], expected: list[str]
) -> None:
    b = watching(FakeChannels(*failures))

    run_id = start(b, SEND)

    assert ended(b, run_id) is WorkflowRunStatus.FAILED
    assert claims(b) == expected


def test_a_message_refused_halfway_keeps_the_ids_already_sent() -> None:
    b = watching(FakeChannels(None, NodeFailedError("send_refused")))

    sent = b.nodes(start(b, SEND))["send"]

    assert (sent.status, sent.outputs["message_ids"]) == (NodeRunStatus.FAILED, ["1"])


def test_a_write_that_failed_without_proof_keeps_the_items() -> None:
    b = watching()
    b.http.fail_after = 1

    assert ended(b, start(b, ORDER)) is WorkflowRunStatus.FAILED
    assert claims(b) == ["uncertain"]


def test_a_write_that_happened_keeps_the_items() -> None:
    b = watching()

    assert ended(b, start(b, ORDER, BREAK)) is WorkflowRunStatus.FAILED
    assert claims(b) == ["uncertain"]


def test_a_message_cut_off_by_a_crash_keeps_the_items() -> None:
    b = watching(FakeChannels(WorkerDiedError()))
    with pytest.raises(WorkerDiedError):
        start(b, SEND)
    [run] = b.service.runs.recent(b.workspace_id, b.workflow_id, RunFilter(), 1)

    b.service.fail_unexpectedly(run.id)

    assert claims(b) == ["uncertain"]


def test_a_disabled_write_does_not_count() -> None:
    b = watching()

    assert ended(b, start(b, {**SEND, "disabled": True}, BREAK)) is WorkflowRunStatus.FAILED
    assert claims(b) == []


@pytest.mark.parametrize(("refused", "expected"), [("A", []), ("B", ["uncertain"])])
def test_a_message_sent_in_an_earlier_pass_counts(refused: str, expected: list[str]) -> None:
    b = watching(models=FakeModels(refuse=(refused.lower(),)))
    nodes, edges = pipeline(
        {**node("each", "for_each", list="{{list.text}}"), "version": 2}, llm("ai", "{{item}}"), {**SEND}
    )
    nodes = [START, FETCH, DEDUPE, *nodes[1:]]
    edges = [edge("start", "fetch"), edge("fetch", "dedupe"), edge("dedupe", "list"), *edges[1:]]
    run_id = b.queued(nodes, edges, trigger=RunTrigger.SCHEDULE)

    b.service.advance(run_id)

    assert ended(b, run_id) is WorkflowRunStatus.FAILED
    assert claims(b) == expected


@pytest.mark.parametrize(("before", "expected"), [((), []), ((SEND,), ["uncertain"])])
def test_stopping_a_waiting_run_settles_its_items(before: tuple[dict[str, Any], ...], expected: list[str]) -> None:
    b = watching(later=lambda *_: None)
    run_id = start(b, *before, node("wait", "wait", seconds=3600))
    assert ended(b, run_id) is WorkflowRunStatus.WAITING
    assert claims(b) == ["pending"]

    b.service.stop(cast(Any, type("Admin", (), {"workspace_id": b.workspace_id})()), run_id)

    assert ended(b, run_id) is WorkflowRunStatus.STOPPED
    assert claims(b) == expected


AGENT = node("step", "agent", mode="define", message="Hi", instructions="", model={})
CHOSEN = node("step", "agent", mode="use", message="Hi", agent_id="a")
TOOL = node("step", "tool", tool="refund")
CHILD = node("step", "execute_workflow", workflow_id="w", version=1)


@pytest.mark.parametrize(
    ("step", "code", "attempts", "acted"),
    [
        (AGENT, "model_unavailable", 1, False),
        ({**AGENT, "settings": {**AGENT["settings"], "tools": [{"name": "refund"}]}}, "model_unavailable", 1, True),
        (CHOSEN, "model_unavailable", 1, True),
        (TOOL, "invalid_arguments", 1, False),
        (TOOL, "tool_error", 1, True),
        (TOOL, "tool_unavailable", 2, True),
        (CHILD, "queue_full", 1, False),
        (CHILD, "child_failed", 1, True),
    ],
)
def test_which_failures_prove_that_nothing_was_done(
    step: dict[str, Any], code: str, attempts: int, acted: bool
) -> None:
    graph = parse({"version": 1, "nodes": [START, step], "edges": []}, 10)
    state = NodeState("step", NodeRunStatus.FAILED, None, {}, attempts, code, None, None)

    assert may_have_acted(graph, [state], lambda _: None) is acted
