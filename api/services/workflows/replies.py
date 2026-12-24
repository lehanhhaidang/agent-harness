"""What the caller of a waiting webhook gets (spec W10-08)."""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from domain.workflows.replies import HEADER_VALUE, Respond, RespondWith
from domain.workflows.values import fill, fill_typed
from services.workflows.run_contracts import NodeFailedError, NodeResult, Reply, WorkflowRunId
from services.workflows.step_contracts import Step, StepTools

LOOK_AGAIN_SECONDS = 5
"""How long a waiting caller relies on the signal before looking for the answer itself."""


class ReplySignal(Protocol):
    async def wait(self, run_id: WorkflowRunId, seconds: float) -> None:
        """Return when the run's caller is woken, or after `seconds`."""
        ...


@dataclass(frozen=True, slots=True)
class WebhookCall:
    run_id: WorkflowRunId
    wait_seconds: int | None
    """How long the caller waits for the run's answer; None when it does not."""


async def wait_for_reply[T](
    read: Callable[[WorkflowRunId], T | None],
    signal: ReplySignal,
    run_id: WorkflowRunId,
    seconds: float,
    clock: Callable[[], float] = time.monotonic,
) -> T | None:
    """What `read` gives once it gives something, or None when time is up. Holds no thread while it waits."""
    deadline = clock() + seconds
    while (reply := await asyncio.to_thread(read, run_id)) is None:
        left = deadline - clock()
        if left <= 0:
            return None
        await signal.wait(run_id, min(left, LOOK_AGAIN_SECONDS))
    return reply


def respond(step: Step, deps: StepTools) -> NodeResult:
    if deps.replies is None:
        raise NodeFailedError("resources_unavailable")
    settings = Respond.model_validate(step.settings)
    headers = {name: fill(value, step.scope) for name, value in settings.headers.items()}
    if not all(HEADER_VALUE.fullmatch(value) for value in headers.values()):
        raise NodeFailedError("invalid_header")
    reply = Reply(settings.status, headers, settings.respond_with.value, _body(settings, step))
    if not deps.replies(step.run_id, step.key, reply):
        raise NodeFailedError("multiple_responses")
    if deps.woken:
        deps.woken(step.run_id)
    return NodeResult({"status": reply.status, "body": reply.body}, "out")


def _body(settings: Respond, step: Step) -> Any:
    if settings.respond_with is RespondWith.EMPTY:
        return None
    if settings.respond_with is RespondWith.TEXT:
        return fill(settings.body or "", step.scope)
    return fill_typed(settings.body, step.scope)
