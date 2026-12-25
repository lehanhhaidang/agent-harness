"""A run that ends closes the steps still open and stops what they wait for (spec W12)."""

from dataclasses import dataclass, field, replace
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from enums.chat import MessageStatus
from enums.workflows import NodeRunStatus, WorkflowRunStatus
from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import WorkflowRequest
from models.workflows import WorkflowNodeAttempt
from services.workflows.agents import WorkflowAgentService
from services.workflows.run_contracts import AgentState, DefinedAgent, NodeFailedError, WorkflowRunId
from tests.unit.services.workflows.support import Bench, bench, chain, node
from tests.unit.services.workflows.test_child_runs import admin, status, waiting_pair
from tests.unit.services.workflows.test_containers import START, each, pipeline


@dataclass
class SlowAgents:
    """Agents that never finish on their own."""

    stopped: list[UUID] = field(default_factory=list)

    def defined(self, workspace_id: WorkspaceId, agent: DefinedAgent) -> UUID:
        raise NotImplementedError

    def create(self, workspace_id: WorkspaceId, agent_id: UUID, message: str, run_id: UUID) -> UUID:
        del workspace_id, agent_id, message
        return run_id

    def launch(self, chat_run_id: UUID) -> None: ...

    def state(self, chat_run_id: UUID) -> AgentState:
        del chat_run_id
        return AgentState(finished=False)

    def stop(self, chat_run_id: UUID) -> None:
        self.stopped.append(chat_run_id)


def waiting_for_agent() -> tuple[Bench, SlowAgents, WorkflowRunId, UUID]:
    """A run whose For-each waits for the agent of its first item, and that agent's chat run."""
    agents = SlowAgents()
    b = bench(agents=agents)
    run = b.queued(*pipeline(each(), node("score", "agent", mode="use", agent_id=str(uuid4()), message="{{item}}")))
    b.service.advance(run)
    assert status(b, run) is WorkflowRunStatus.WAITING
    return b, agents, run, b.service.runs.waited_on(run)["each:0:score"]


def states(b: Bench, run: WorkflowRunId) -> dict[str, NodeRunStatus]:
    return {key: step.status for key, step in b.nodes(run).items()}


CLOSED = {
    "start": NodeRunStatus.SUCCEEDED,
    "list": NodeRunStatus.SUCCEEDED,
    "each": NodeRunStatus.STOPPED,
    "each:0:score": NodeRunStatus.STOPPED,
}


def test_stopping_closes_the_container_its_step_and_the_agents_chat() -> None:
    b, agents, run, chat = waiting_for_agent()

    b.service.stop(admin(b), run)

    assert status(b, run) is WorkflowRunStatus.STOPPED
    assert states(b, run) == CLOSED
    assert b.nodes(run)["each"].finished_at is not None
    assert agents.stopped == [chat]
    with b.sessions() as session:
        attempts = session.scalars(select(WorkflowNodeAttempt).where(WorkflowNodeAttempt.run_id == run)).all()
        assert {a.status for a in attempts} == {NodeRunStatus.SUCCEEDED, NodeRunStatus.STOPPED}
        assert all(a.finished_at for a in attempts)


def test_the_chat_ending_later_does_not_move_a_stopped_run() -> None:
    b, _, run, chat = waiting_for_agent()
    b.service.stop(admin(b), run)
    b.queue.sent.clear()

    b.service.continue_after(chat)

    assert b.queue.sent == []


def test_a_worker_that_died_after_the_stop_leaves_the_rest_to_the_next() -> None:
    """The run is stopped and its steps are closed, but nobody told the chat."""
    b, agents, run, chat = waiting_for_agent()
    b.service.runs.request_stop(b.workspace_id, run)
    assert states(b, run) == CLOSED

    b.service.advance(run)

    assert agents.stopped == [chat]
    assert states(b, run) == CLOSED


@pytest.mark.parametrize("ending", ["timeout", "crash"])
def test_a_run_that_fails_closes_its_open_steps_too(ending: str) -> None:
    b, agents, run, chat = waiting_for_agent()
    if ending == "timeout":
        b.service.runs.add_working_ms(run, 10**9)
        b.service.advance(run)
    else:
        b.service.fail_unexpectedly(run)

    assert status(b, run) is WorkflowRunStatus.FAILED
    assert states(b, run) == CLOSED
    assert agents.stopped == [chat]


def test_a_stop_just_before_the_run_begins_to_wait_is_not_missed() -> None:
    agents = SlowAgents()
    b = bench(agents=agents)
    run = b.queued(*chain(START, node("score", "agent", mode="use", agent_id=str(uuid4()), message="Hi")))
    launch = agents.launch

    def stop_meanwhile(chat_run_id: UUID) -> None:
        b.service.runs.request_stop(b.workspace_id, run)
        launch(chat_run_id)

    cast(Any, agents).launch = stop_meanwhile
    b.service.advance(run)

    assert status(b, run) is WorkflowRunStatus.STOPPED
    assert states(b, run)["score"] is NodeRunStatus.STOPPED
    assert len(agents.stopped) == 1


def test_a_child_run_and_both_sides_steps_are_closed() -> None:
    b, parent, child = waiting_pair()

    b.service.stop(admin(b), parent)

    assert status(b, child) is WorkflowRunStatus.STOPPED
    assert states(b, parent)["sub"] is NodeRunStatus.STOPPED
    assert states(b, child)["pause"] is NodeRunStatus.STOPPED


def test_a_child_is_stopped_even_when_the_first_try_died() -> None:
    b, parent, child = waiting_pair()
    b.service.runs.request_stop(b.workspace_id, parent)

    b.service.advance(parent)

    assert status(b, child) is WorkflowRunStatus.STOPPED


def test_a_question_nobody_can_answer_any_more_is_cancelled() -> None:
    b = bench()
    run = b.queued(*chain(START, node("end", "end", outputs=[])))
    with b.sessions.begin() as session:
        for state in ("pending", "approved"):
            session.add(
                WorkflowRequest(
                    workspace_id=b.workspace_id,
                    run_id=run,
                    node_key=state,
                    kind="approval",
                    message="?",
                    details={},
                    expires_at=utcnow(),
                    status=state,
                )
            )

    b.service.runs.finish(run, WorkflowRunStatus.FAILED, {}, NodeFailedError("x"))

    with b.sessions() as session:
        found = {r.node_key: r.status for r in session.scalars(select(WorkflowRequest))}
    assert found == {"pending": "cancelled", "approved": "approved"}


@pytest.mark.parametrize(
    ("chat", "asked"), [(MessageStatus.RUNNING, 1), (MessageStatus.WAITING, 1), (MessageStatus.SUCCEEDED, 0), (None, 0)]
)
def test_an_agents_chat_is_stopped_like_any_chat(chat: MessageStatus | None, asked: int) -> None:
    """The flag stops one a worker is on; cancelling stops one that waits for an approval."""
    flagged: list[UUID] = []
    cancelled: list[UUID] = []
    service = replace(
        cast(Any, WorkflowAgentService(*[cast(Any, None)] * 9)),
        runs=SimpleNamespace(load=lambda _: chat and SimpleNamespace(status=chat)),
        stop_flags=SimpleNamespace(request_stop=flagged.append),
        pauses=SimpleNamespace(cancel=cancelled.append),
    )

    service.stop(uuid4())

    assert (len(flagged), len(cancelled)) == (asked, asked)
