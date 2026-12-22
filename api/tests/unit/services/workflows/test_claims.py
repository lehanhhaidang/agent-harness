"""An item claimed by a run stays claimed for later runs, and stays usable for the run itself."""

from enums.workflows import RunTrigger, WorkflowRunStatus
from tests.unit.services.workflows.support import bench, chain, node

START, END = node("start", "start"), node("end", "end", outputs=[])


def test_a_key_stays_with_the_run_that_claimed_it() -> None:
    b = bench()
    first, second = (b.queued(*chain(START, END), trigger=RunTrigger.SCHEDULE) for _ in range(2))
    claim = b.service.steps.resources.claim  # pyrefly: ignore[missing-attribute]

    assert claim(b.workspace_id, first, "dedupe", "a")
    assert claim(b.workspace_id, first, "dedupe", "a"), "the step ran again after a crash"
    assert not claim(b.workspace_id, second, "dedupe", "a")

    b.service.runs.finish(first, WorkflowRunStatus.SUCCEEDED, {})
    assert not claim(b.workspace_id, second, "dedupe", "a")
