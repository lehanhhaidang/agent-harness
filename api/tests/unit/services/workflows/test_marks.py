"""Remove duplicates keeping only what is higher or later than in earlier runs (spec W10-07)."""

from decimal import Decimal
from typing import Any, cast

import pytest

from enums.workflows import Keep, RunTrigger, WorkflowRunStatus
from models import WorkflowRun
from repositories.workflows.resource_repository import SqlResourceStore
from services.workflows.run_contracts import NewRun, NodeFailedError, WorkflowRunId
from tests.unit.services.workflows.support import Bench, bench, node
from tests.unit.services.workflows.test_claims import BREAK, SEND, FakeChannels
from tests.unit.services.workflows.test_containers import edge

BIG = 9007199254740993
"""2^53 + 1, which a float cannot tell from 2^53."""


def make() -> Bench:
    return bench(channels=FakeChannels(), later=lambda *_: None)


def queue(
    b: Bench, values: list[Any], *steps: dict[str, Any], mode: str = "higher", trigger: RunTrigger = RunTrigger.SCHEDULE
) -> WorkflowRunId:
    source = {"node_key": "start", "port": "out", "path": ["body", "rows"]}
    newer = node("new", "remove_duplicates", source=source, keys=[["id"]], persistent=True, mode=mode)
    nodes = [node("start", "start"), newer, *steps]
    edges = [edge(a["key"], z["key"]) for a, z in zip(nodes, nodes[1:], strict=False)]
    graph = {"version": 1, "nodes": nodes, "edges": edges}
    start = {"inputs": {}, "body": {"rows": [{"id": v} for v in values]}}
    return b.service.runs.create(b.workspace_id, NewRun(b.workflow_id, 1, trigger, graph, start, None))


def run(b: Bench, values: list[Any], *steps: dict[str, Any], **options: Any) -> Any:
    """The ids that got through, or the error of the step."""
    run_id = queue(b, values, *steps, **options)
    b.service.advance(run_id)
    result = b.nodes(run_id)["new"]
    return result.error_code or [row["json"]["id"] for row in result.outputs["items"]]


def mark(b: Bench) -> str | None:
    found = store(b).marks(b.workspace_id, b.workflow_id)
    return found[0].value if found else None


def test_only_higher_numbers_pass_and_the_mark_never_goes_down() -> None:
    b = make()

    assert run(b, [3, 1, 2]) == [3, 1, 2]
    assert run(b, [5, 3, 4]) == [5, 4]
    assert run(b, [1]) == []
    assert run(b, [5, "5.5"]) == ["5.5"]
    assert mark(b) == "5.5"


def test_long_ids_are_compared_exactly() -> None:
    b = make()

    assert run(b, [str(BIG - 1)]) == [str(BIG - 1)]
    assert run(b, [str(BIG), BIG - 1]) == [str(BIG)]
    assert run(b, [BIG]) == []


def test_times_are_compared_across_zones_and_formats() -> None:
    b = make()

    assert len(run(b, ["2026-12-24T10:00:00+07:00"], mode="later")) == 1
    assert run(b, ["2026-12-24T03:00:00Z", "2026-12-24T03:00:00"], mode="later") == []
    feed = "Thu, 24 Dec 2026 03:00:01 GMT"
    assert run(b, [feed], mode="later") == [feed]
    assert mark(b) == "2026-12-24T03:00:01+00:00"


@pytest.mark.parametrize(
    ("mode", "bad"),
    [
        ("higher", None),
        ("higher", ""),
        ("higher", True),
        ("higher", "NaN"),
        ("higher", "1_0"),
        ("higher", "9" * 65),
        ("higher", [1]),
        ("later", 5),
        ("later", "tomorrow"),
        ("later", None),
    ],
)
def test_an_unreadable_value_stops_the_step_and_stores_nothing(mode: str, bad: Any) -> None:
    b = make()
    good = 7 if mode == "higher" else "2026-12-24"

    assert run(b, [good, bad], mode=mode) == "mark_value_invalid"
    assert mark(b) is None


def test_the_error_names_the_item() -> None:
    b = make()
    run_id = queue(b, [1, "x"])
    b.service.advance(run_id)

    assert "Item 2" in (b.nodes(run_id)["new"].error_message or "")


def test_items_come_back_when_the_run_failed_before_sending() -> None:
    b = make()
    run(b, [1])

    assert run(b, [2], BREAK) == [2]
    assert mark(b) == "1"
    assert run(b, [2], SEND, BREAK) == [2]
    assert mark(b) == "2"
    assert run(b, [2]) == []


def store(b: Bench) -> SqlResourceStore:
    return SqlResourceStore(b.sessions)


def newer(b: Bench, run_id: WorkflowRunId, *values: int) -> list[bool]:

    return store(b).newer(b.workspace_id, run_id, "new", Keep.HIGHER, [Decimal(v) for v in values])


def test_one_run_keeps_comparing_with_the_mark_from_before_it() -> None:
    b = make()
    run(b, [1])
    this = queue(b, [])

    assert newer(b, this, 5) == [True]
    assert newer(b, this, 3, 5) == [True, True], "another pass, or the step again after a crash"
    b.service.runs.finish(this, WorkflowRunStatus.SUCCEEDED, {})
    assert mark(b) == "5"


def test_another_run_waits_for_an_open_one_only_when_it_has_something_new() -> None:
    b = make()
    run(b, [1])
    first, second = queue(b, []), queue(b, [])
    newer(b, first, 5)

    assert newer(b, second, 1) == [False]
    with pytest.raises(NodeFailedError) as busy:
        newer(b, second, 6)
    assert (busy.value.code, busy.value.retryable) == ("mark_busy", True)
    with pytest.raises(NodeFailedError, match="mark_busy"):
        store(b).forget_mark(b.workspace_id, b.workflow_id, "new")

    b.service.runs.finish(first, WorkflowRunStatus.FAILED, {}, release=True)
    assert newer(b, second, 5) == [True]


def test_a_mark_left_by_a_run_that_is_gone_counts() -> None:
    b = make()
    newer(b, cast(Any, queue(b, [])), 5)

    with b.sessions.begin() as session:
        session.query(WorkflowRun).delete()

    assert newer(b, queue(b, []), 5, 6) == [False, True]


def test_a_test_run_lets_everything_through_and_stores_nothing() -> None:
    b = make()
    run(b, [5])

    assert run(b, [1, 9], trigger=RunTrigger.TEST) == [1, 9]
    assert mark(b) == "5"


def test_changing_the_kind_needs_the_mark_cleared() -> None:
    b = make()
    run(b, [5])

    assert run(b, ["2026-12-24"], mode="later") == "mark_mode_changed"
    store(b).forget_mark(b.workspace_id, b.workflow_id, "new")
    assert run(b, ["2026-12-24"], mode="later") == ["2026-12-24"]


def test_nothing_is_compared_without_the_persistent_setting() -> None:
    b = make()
    source = {"node_key": "start", "port": "out", "path": ["body", "rows"]}
    step = node("new", "remove_duplicates", source=source, keys=[["id"], ["n"]], mode="higher")
    graph = {"version": 1, "nodes": [node("start", "start"), step], "edges": [edge("start", "new")]}
    start = {"inputs": {}, "body": {"rows": [{"id": "x", "n": 1}] * 2}}
    run_id = b.service.runs.create(b.workspace_id, NewRun(b.workflow_id, 1, RunTrigger.SCHEDULE, graph, start, None))
    b.service.advance(run_id)

    assert b.nodes(run_id)["new"].outputs["count"] == 1
