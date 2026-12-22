"""What the workflow list tells about each workflow without opening it."""

from typing import Any

import pytest

from domain.workflows.graph import triggers_of
from enums.workflows import RunTrigger, WorkflowRunStatus
from repositories.workflows.workflow_repository import SqlWorkflowStore
from tests.unit.services.workflows.support import bench, node


@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        ({}, [RunTrigger.MANUAL]),
        ({"webhook": False, "schedule": None}, [RunTrigger.MANUAL]),
        ({"webhook": True, "schedule": {"cron": "0 8 * * *"}}, [RunTrigger.SCHEDULE, RunTrigger.WEBHOOK]),
        ({"error_workflow_id": "x"}, [RunTrigger.ERROR]),
    ],
)
def test_triggers_come_from_the_start_step(settings: dict[str, Any], expected: list[RunTrigger]) -> None:
    assert list(triggers_of({"nodes": [node("start", "start", **settings)]})) == expected
    assert triggers_of({"nodes": []}) == ()


def test_the_last_run_is_the_newest_that_was_not_a_test() -> None:
    b = bench()
    store = SqlWorkflowStore(b.sessions)
    assert store.all(b.workspace_id)[0].last_run is None

    b.queued([node("start", "start")], [])
    newest = b.queued([node("start", "start")], [], RunTrigger.SCHEDULE)
    b.queued([node("start", "start")], [], RunTrigger.TEST)
    b.service.runs.finish(newest, WorkflowRunStatus.FAILED, {})

    (summary,) = store.all(b.workspace_id)
    assert summary.last_run is not None
    assert (summary.last_run.id, summary.last_run.status) == (newest, WorkflowRunStatus.FAILED)
