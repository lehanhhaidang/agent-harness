"""Waiting for the answer to a question a step has sent."""

from collections.abc import Callable, Mapping
from typing import Any, NoReturn

from enums.workflows import WorkflowRequestStatus
from services.workflows.run_contracts import NewRequest, NodeFailedError, NodeWaitingError
from services.workflows.step_contracts import Step, StepTools


def wait_for(
    step: Step,
    deps: StepTools,
    question: NewRequest,
    outputs: Mapping[str, Any],
    asked: Callable[[], None] | None = None,
) -> NoReturn:
    """Store the question that was just sent and wait; `asked` is done once the run sleeps. Raises
    `NodeWaitingError` with `outputs` and the question as `request_id`."""
    if deps.requests is None:
        raise NodeFailedError("ask_unavailable")
    requests, later = deps.requests, deps.later
    created = requests.create(step.workspace_id, question)

    def asleep() -> None:
        if asked is not None:
            asked()
        # An answer that came before the run slept had nobody to wake.
        if later is not None and requests.state(created).status != WorkflowRequestStatus.PENDING:
            later(step.run_id, 0)

    raise NodeWaitingError(created, {**outputs, "request_id": str(created)}, then=asleep)
