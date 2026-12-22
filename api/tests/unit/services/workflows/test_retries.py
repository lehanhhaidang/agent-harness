"""A failed step tries again later without holding a worker, and never more often than configured."""

from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Any

import pytest

from enums.workflows import NodeRunStatus, WorkflowRunStatus
from libs.clock import utcnow
from services.workflows.run_contracts import ModelAnswer, NodeFailedError, WorkflowRunId
from tests.unit.services.workflows.support import Bench, WorkerDiedError, bench, chain, node


@dataclass
class Models:
    """Raises the given errors in order, then answers."""

    errors: list[Exception]
    calls: int = 0

    def complete(self, *_: Any) -> ModelAnswer:
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return ModelAnswer("done")


@dataclass
class Later:
    waits: list[float] = field(default_factory=list)

    def __call__(self, run_id: WorkflowRunId, seconds: float) -> None:
        del run_id
        self.waits.append(seconds)


def busy(**extra: Any) -> NodeFailedError:
    return NodeFailedError("model_unavailable", **extra)


def ready(models: Models, retry: int = 2) -> tuple[Bench, Later, WorkflowRunId]:
    later = Later()
    b = bench(models=models, later=later)
    ask = node("ask", "llm", model={"provider": "openai", "model": "m"}, message="Hi", retry=retry)
    return b, later, b.queued(*chain(node("start", "start"), ask, node("end", "end", outputs=[])))


def pass_time(b: Bench, seconds: float) -> Bench:
    return replace(b, service=replace(b.service, clock=lambda: utcnow() + timedelta(seconds=seconds)))


def status(b: Bench, run: WorkflowRunId) -> WorkflowRunStatus:
    found = b.service.runs.load(run)
    assert found is not None
    return found.summary.status


def test_the_run_waits_between_attempts_and_the_pause_doubles() -> None:
    models = Models([busy(), busy()])
    b, later, run = ready(models)
    b.service.advance(run)
    assert (models.calls, status(b, run)) == (1, WorkflowRunStatus.WAITING)

    b.service.advance(run)
    assert models.calls == 1, "a message that comes early must not shorten the pause"

    pass_time(b, 60).service.advance(run)
    pass_time(b, 120).service.advance(run)

    assert 10 <= later.waits[0] <= 11
    assert 20 <= later.waits[1] <= 22
    assert (models.calls, status(b, run)) == (3, WorkflowRunStatus.SUCCEEDED)
    attempts = [a for a in b.service.runs.attempts(b.workspace_id, run) if a.key == "ask"]
    assert [a.status for a in attempts] == [NodeRunStatus.FAILED, NodeRunStatus.FAILED, NodeRunStatus.SUCCEEDED]


def test_the_last_failure_ends_the_run() -> None:
    models = Models([busy(), busy(), busy()])
    b, _, run = ready(models, retry=1)
    b.service.advance(run)
    pass_time(b, 60).service.advance(run)
    assert (models.calls, status(b, run)) == (2, WorkflowRunStatus.FAILED)


def test_a_dead_worker_does_not_reset_the_count() -> None:
    models = Models([busy(), WorkerDiedError(), busy(), busy()])
    b, _, run = ready(models, retry=1)
    b.service.advance(run)
    later = pass_time(b, 60)
    with pytest.raises(WorkerDiedError):
        later.service.advance(run)

    later.service.advance(run)

    assert (models.calls, status(b, run)) == (3, WorkflowRunStatus.FAILED)


def test_a_failure_that_cannot_pass_is_not_tried_again() -> None:
    models = Models([busy(retryable=False)])
    b, _, run = ready(models)
    b.service.advance(run)
    assert (models.calls, status(b, run)) == (1, WorkflowRunStatus.FAILED)


def test_the_service_decides_how_long_to_wait_when_it_says_so() -> None:
    b, later, run = ready(Models([busy(retry_after_seconds=90)]))
    b.service.advance(run)
    assert later.waits == [90]


def test_a_run_stopped_between_attempts_stays_stopped() -> None:
    models = Models([busy()])
    b, _, run = ready(models)
    b.service.advance(run)
    b.service.runs.request_stop(b.workspace_id, run)

    pass_time(b, 60).service.advance(run)

    assert (models.calls, status(b, run)) == (1, WorkflowRunStatus.STOPPED)


def test_the_minute_tick_wakes_a_retry_whose_message_was_lost() -> None:
    b, _, run = ready(Models([busy()]))
    b.service.advance(run)
    pass_time(b, 60).service.fire_schedules()
    assert b.queue.sent == [run]
