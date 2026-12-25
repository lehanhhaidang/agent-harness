"""A worker that dies in the middle of a step never makes the step act twice."""

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4

import pytest

from enums.workflows import NodeRunStatus
from libs.caller import WorkspaceId
from services.workflows.run_contracts import AgentState, DefinedAgent, NewRequest, RequestState
from tests.unit.services.workflows.support import WorkerDiedError, bench, chain, node

START, END = node("start", "start"), node("end", "end", outputs=[])


def test_a_post_the_server_may_have_got_is_not_sent_again() -> None:
    b = bench()
    b.http.die_after = 1
    run = b.queued(*chain(START, node("post", "http_request", url="https://x.test/orders", method="POST"), END))
    with pytest.raises(WorkerDiedError):
        b.service.advance(run)

    b.service.advance(run)

    assert len(b.http.calls) == 1
    assert b.nodes(run)["post"].error_code == "tool_outcome_unknown"
    assert [a.key for a in b.service.runs.unresolved(b.workspace_id, b.workflow_id)] == ["post"]


@pytest.mark.parametrize("settings", [{}, {"method": "POST", "read_only": True}])
def test_a_request_that_changes_nothing_runs_again(settings: dict[str, Any]) -> None:
    b = bench()
    b.http.die_after = 1
    run = b.queued(*chain(START, node("get", "http_request", url="https://x.test/orders", **settings), END))
    with pytest.raises(WorkerDiedError):
        b.service.advance(run)

    b.service.advance(run)

    assert len(b.http.calls) == 2
    assert b.nodes(run)["get"].status is NodeRunStatus.SUCCEEDED


@dataclass
class DyingRequests:
    """Stores a request, then the worker dies before the run knows about it."""

    stored: dict[UUID, NewRequest] = field(default_factory=dict)
    asked: int = 0

    def create(self, workspace_id: WorkspaceId, new: NewRequest) -> UUID:
        del workspace_id
        self.asked += 1
        self.stored.setdefault(new.id, new)
        if self.asked == 1:
            raise WorkerDiedError
        return new.id

    def state(self, request_id: UUID) -> RequestState:
        assert request_id in self.stored
        return RequestState("pending", None, None)


def test_a_question_is_asked_once() -> None:
    requests = DyingRequests()
    b = bench(requests=requests)
    ask = node("ask", "ask", kind="confirm", message="Go on?")
    run = b.queued(*chain(START, ask, END))
    with pytest.raises(WorkerDiedError):
        b.service.advance(run)

    b.service.advance(run)

    assert (requests.asked, len(requests.stored)) == (2, 1)
    assert b.nodes(run)["ask"].status is NodeRunStatus.WAITING


@dataclass
class DyingAgents:
    created: list[UUID] = field(default_factory=list)

    def defined(self, workspace_id: WorkspaceId, agent: DefinedAgent) -> UUID:
        raise NotImplementedError

    def create(self, workspace_id: WorkspaceId, agent_id: UUID, message: str, run_id: UUID) -> UUID:
        del workspace_id, agent_id, message
        self.created.append(run_id)
        if len(self.created) == 1:
            raise WorkerDiedError
        return run_id

    def launch(self, chat_run_id: UUID) -> None: ...

    def stop(self, chat_run_id: UUID) -> None: ...

    def state(self, chat_run_id: UUID) -> AgentState:
        raise NotImplementedError


def test_an_agent_run_keeps_its_id_after_a_crash() -> None:
    agents = DyingAgents()
    b = bench(agents=agents)
    run = b.queued(*chain(START, node("agent", "agent", mode="use", agent_id=str(uuid4()), message="Hi"), END))
    with pytest.raises(WorkerDiedError):
        b.service.advance(run)

    b.service.advance(run)

    assert len(agents.created) == 2
    assert len(set(agents.created)) == 1
