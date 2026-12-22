"""The run history says why a schedule started nothing, and a failure is reported even if the worker dies."""

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import pytest

from domain.workflows.graph import dump, parse
from enums.accounts import WorkspaceRole
from enums.workflows import RunTrigger, WorkflowRunStatus
from libs.caller import AccountId, AdminCaller
from libs.clock import utcnow
from models import Workflow, WorkflowNodeRun
from services.workflows.contracts import TriggerTarget, WorkflowId
from services.workflows.run_contracts import NodeFailedError, RunFilter
from tests.unit.services.workflows.support import Bench, bench, chain, node

START, END = node("start", "start"), node("end", "end", outputs=[])


def graph_of(start: dict[str, Any]) -> dict[str, Any]:
    nodes, edges = chain(start, END)
    return dump(parse({"version": 1, "nodes": nodes, "edges": edges}, 50))


def with_workflows(b: Bench, start: dict[str, Any], **methods: Any) -> None:
    """The bench's service, whose published version starts with `start`."""
    given = {
        "error_handlers": lambda *_: [],
        "due": lambda *_: [],
        "version": lambda *_: SimpleNamespace(graph=graph_of(start)),
        "move_next_run": lambda *_: True,
        "get": lambda *_: None,
    }
    schedules = SimpleNamespace(next_after=lambda *_: utcnow() + timedelta(days=1))
    b.service = replace(
        b.service, workflows=cast(Any, SimpleNamespace(**given | methods)), schedules=cast(Any, schedules)
    )


def runs(b: Bench, wanted: RunFilter | None = None) -> list[tuple[WorkflowRunStatus, str | None]]:
    found = b.service.runs.recent(b.workspace_id, b.workflow_id, wanted or RunFilter(), 50)
    return [(run.status, run.error_code) for run in found]


@pytest.mark.parametrize(
    ("late", "open_runs", "schedule", "reason"),
    [
        (0, 1, {}, "still_running"),
        (0, 10, {"skip_if_running": False}, "too_many_runs"),
        (10, 0, {"missed": "skip"}, "schedule_missed"),
    ],
)
def test_a_scheduled_time_that_starts_nothing_is_in_the_history(
    late: int, open_runs: int, schedule: dict[str, Any], reason: str
) -> None:
    b = bench()
    target = TriggerTarget(b.workspace_id, b.workflow_id, True, 1, utcnow() - timedelta(minutes=late))
    start = node("start", "start", schedule={"cron": "0 8 * * *", "timezone": "UTC", **schedule})
    with_workflows(b, start, due=lambda *_: [target])
    for _ in range(open_runs):
        b.queued(*chain(START, END))

    assert b.service.fire_schedules() == 0
    assert runs(b, RunFilter(status=WorkflowRunStatus.SKIPPED)) == [(WorkflowRunStatus.SKIPPED, reason)]
    assert b.queue.sent == []


def failed(b: Bench, trigger: RunTrigger) -> Any:
    run_id = b.queued(*chain(START, END), trigger)
    b.service.runs.finish(run_id, WorkflowRunStatus.FAILED, {}, NodeFailedError("http_status"))
    return run_id


def test_a_failure_nobody_was_told_about_is_told_by_the_minute_tick_once() -> None:
    b = bench()
    with b.sessions.begin() as session:
        handler = Workflow(workspace_id=b.workspace_id, name="Alert")
        session.add(handler)
        session.flush()
        handler_id = WorkflowId(handler.id)
    target = TriggerTarget(b.workspace_id, handler_id, True, 1, None)
    with_workflows(b, START, error_handlers=lambda *_: [target])
    failed(b, RunTrigger.SCHEDULE)
    for silent in (RunTrigger.TEST, RunTrigger.ERROR):
        failed(b, silent)

    b.service.fire_schedules()
    assert b.queue.sent == []  # the worker that ended the run may still be doing it

    b.service = replace(b.service, clock=lambda: utcnow() + timedelta(minutes=2))
    b.service.fire_schedules()
    b.service.fire_schedules()
    told = b.service.runs.recent(b.workspace_id, handler_id, RunFilter(), 50)
    assert [run.trigger for run in told] == [RunTrigger.ERROR]
    assert b.service.runs.unnotified(utcnow() + timedelta(days=1), 10) == []


def test_a_handler_whose_queue_is_full_hears_later() -> None:
    b = bench()
    target = TriggerTarget(b.workspace_id, WorkflowId(uuid4()), True, 1, None)
    with_workflows(b, START, error_handlers=lambda *_: [target])
    b.service.runs.count_queued = lambda *_: 10  # type: ignore[method-assign]
    run_id = failed(b, RunTrigger.WEBHOOK)
    run = b.service.runs.load(run_id)
    assert run is not None
    b.service._notify_failure(run)
    assert b.service.runs.unnotified(utcnow() + timedelta(days=1), 10) == [run_id]


def test_runs_are_filtered_and_carry_their_tokens() -> None:
    b = bench()
    with_workflows(b, START)
    run_id = failed(b, RunTrigger.WEBHOOK)
    b.queued(*chain(START, END), RunTrigger.MANUAL)
    with b.sessions.begin() as session:
        for key, given in (("a", 3), ("b", 4)):
            row = WorkflowNodeRun(
                workspace_id=b.workspace_id, run_id=run_id, node_key=key, status=cast(Any, "succeeded")
            )
            row.input_tokens, row.output_tokens = given, 1
            session.add(row)

    caller = AdminCaller(workspace_id=b.workspace_id, account_id=AccountId(uuid4()), role=WorkspaceRole.OWNER)
    for wanted in (
        RunFilter(status=WorkflowRunStatus.FAILED),
        RunFilter(trigger=RunTrigger.WEBHOOK),
        RunFilter(error_code="http_status", since=utcnow() - timedelta(hours=1)),
    ):
        (run,) = b.service.recent(caller, b.workflow_id, wanted)
        assert (run.id, run.input_tokens, run.output_tokens) == (run_id, 7, 2)
    assert b.service.recent(caller, b.workflow_id, RunFilter(since=utcnow() + timedelta(hours=1))) == []
