"""A run that waits on a sub-workflow goes on however the sub-workflow ends."""

from dataclasses import replace
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

from enums.workflows import NodeRunStatus, WorkflowRunStatus
from libs.caller import AccountId, AdminCaller
from models import Workflow
from services.workflows.run_contracts import WorkflowRunId
from tests.unit.services.workflows.support import Bench, bench, chain, node

START, END = node("start", "start"), node("end", "end", outputs=[])
NODES, EDGES = chain(START, node("pause", "wait", seconds=3600), END)
PAUSED_CHILD = {"version": 1, "nodes": NODES, "edges": EDGES}


def waiting_pair() -> tuple[Bench, WorkflowRunId, WorkflowRunId]:
    """A parent run waiting on a child run that waits an hour."""
    b = bench(later=lambda *_: None)
    with b.sessions.begin() as session:
        child_workflow = Workflow(workspace_id=b.workspace_id, name="Child")
        session.add(child_workflow)
        session.flush()
        child_workflow_id = str(child_workflow.id)
    b.service = replace(
        b.service,
        workflows=cast(
            Any,
            SimpleNamespace(
                error_handlers=lambda *_: [],
                due=lambda *_: [],
                version=lambda *_: SimpleNamespace(graph=PAUSED_CHILD),
            ),
        ),
    )
    call = node("sub", "execute_workflow", workflow_id=child_workflow_id, version=1, inputs={})
    parent = b.queued(*chain(START, call, END))
    b.service.advance(parent)
    child = b.queue.sent.pop()
    b.service.advance(child)
    assert status(b, parent) is WorkflowRunStatus.WAITING
    assert status(b, child) is WorkflowRunStatus.WAITING
    b.queue.sent.clear()
    return b, parent, child


def status(b: Bench, run_id: WorkflowRunId) -> WorkflowRunStatus:
    run = b.service.runs.load(run_id)
    assert run is not None
    return run.summary.status


def admin(b: Bench) -> AdminCaller:
    return cast(AdminCaller, SimpleNamespace(workspace_id=b.workspace_id, account_id=AccountId(uuid4())))


def assert_parent_failed(b: Bench, parent: WorkflowRunId) -> None:
    assert b.queue.sent == [parent]
    b.service.advance(parent)
    assert status(b, parent) is WorkflowRunStatus.FAILED
    failed = b.nodes(parent)["sub"]
    assert (failed.status, failed.error_code) == (NodeRunStatus.FAILED, "child_failed")


def test_stopping_a_waiting_child_wakes_its_parent() -> None:
    b, parent, child = waiting_pair()
    b.service.stop(admin(b), child)
    assert_parent_failed(b, parent)


def test_a_child_stopped_while_running_wakes_its_parent() -> None:
    b, parent, child = waiting_pair()
    b.service.runs.mark_running(child)
    b.service.stop(admin(b), child)
    assert b.queue.sent == []
    b.service.advance(child)
    assert_parent_failed(b, parent)


def test_a_child_that_fails_unexpectedly_wakes_its_parent() -> None:
    b, parent, child = waiting_pair()
    b.service.fail_unexpectedly(child)
    assert_parent_failed(b, parent)


def test_a_redelivered_task_of_an_ended_child_wakes_its_parent() -> None:
    b, parent, child = waiting_pair()
    b.service.runs.finish(child, WorkflowRunStatus.SUCCEEDED, {"answer": 1})
    b.service.advance(child)
    assert b.queue.sent == [parent]
    b.service.advance(parent)
    assert status(b, parent) is WorkflowRunStatus.SUCCEEDED


def test_the_minute_tick_wakes_a_parent_whose_wake_up_got_lost() -> None:
    b, parent, child = waiting_pair()
    b.service.fire_schedules()
    assert b.queue.sent == []
    b.service.runs.finish(child, WorkflowRunStatus.SUCCEEDED, {"answer": 1})
    b.service.fire_schedules()
    assert b.queue.sent == [parent]
    b.service.advance(parent)
    assert status(b, parent) is WorkflowRunStatus.SUCCEEDED
    b.queue.sent.clear()
    b.service.fire_schedules()
    assert b.queue.sent == []


def test_stopping_a_parent_stops_the_child_it_waits_on() -> None:
    b, parent, child = waiting_pair()
    b.service.stop(admin(b), parent)
    assert status(b, parent) is WorkflowRunStatus.STOPPED
    assert status(b, child) is WorkflowRunStatus.STOPPED


def test_a_parent_asked_to_stop_while_it_began_to_wait_stops_with_its_child() -> None:
    """The stop came between the worker's last look at the run and the moment the run began to wait."""
    b, parent, child = waiting_pair()
    b.service.runs.mark_running(parent)
    b.service.runs.request_stop(b.workspace_id, parent)
    b.service.runs.wait_node(parent, "sub", child, {"run_id": str(child)})
    b.service.fire_schedules()
    assert b.queue.sent == [parent]
    b.service.advance(parent)
    assert status(b, parent) is WorkflowRunStatus.STOPPED
    assert status(b, child) is WorkflowRunStatus.STOPPED
