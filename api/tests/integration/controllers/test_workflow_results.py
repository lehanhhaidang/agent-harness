"""An agent waits for a workflow's result (spec W10-03): real PostgreSQL and Redis, a scripted model.

Nothing runs by itself: a test moves the workflow and the resumed chat run, as workers would.
"""

from dataclasses import replace
from datetime import timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from enums.workflows import WorkflowRunStatus
from libs.clock import utcnow
from services.chat.contracts import RunId
from services.workflows.run_contracts import WorkflowRunId
from tests.integration.controllers.test_approvals import HeldResumes, WorkerDiedError
from tests.integration.controllers.test_widget_chat import InlineQueue, sse
from tests.integration.controllers.test_workflow_runs import edge, node
from tests.integration.controllers.test_workflow_tools import INPUTS, NOTE, TOOL, World

RESULT = {"reply": "result"}
STEPS = [
    node("start", "start", inputs=INPUTS),
    node("note", "template", text=NOTE),
    node("end", "end", outputs=[{"name": "refund", "value": "{{note.text}}"}]),
]
EDGES = [edge("start", "note"), edge("note", "end")]


class Waiting(World):
    """The Refund tool answers with its result."""

    def __init__(self, client: TestClient, mode: str = "allow", **settings: str) -> None:
        super().__init__(client)
        self.publish(STEPS, EDGES, self.workflow)
        changed = {"settings": {**RESULT, **settings}, "policy": {"mode": mode}}
        saved = client.patch(f"{self.attached}/{TOOL}", json=changed, headers=self.csrf)
        assert saved.status_code == 200, saved.text
        self.resumes = HeldResumes()
        self._use(replace(self.services.approvals, queue=self.resumes))

    def _use(self, approvals) -> None:
        services = self.services
        chat_runs = replace(services.chat_runs, pauses=approvals)
        self.client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
            services,
            approvals=approvals,
            chat_runs=chat_runs,
            chat=replace(services.chat, pauses=approvals, queue=InlineQueue(chat_runs)),
            workflow_runs=replace(services.workflow_runs, chats=approvals.workflow_ended),
        )

    def at(self, later: timedelta) -> None:
        self._use(replace(self.services.approvals, clock=lambda: utcnow() + later))

    def start(self) -> str:
        """Ask, leaving the chat run waiting."""
        body = {"query": "Refund A-7", "external_user_id": "an", "response_mode": "blocking"}
        response = self.client.post("/v1/chat/messages", json=body, headers=self.key)
        assert response.status_code == 504, response.text  # nothing to answer: the caller waits, then reads it later
        return response.json()["run_id"]

    def chat(self, run_id: str) -> dict:
        return self.client.get(f"/v1/runs/{run_id}?external_user_id=an", headers=self.key).json()

    def work(self) -> int:
        """Continue the queued chat runs; how many there were."""
        queued, self.resumes.queued[:] = list(self.resumes.queued), []
        for run_id in queued:
            assert self.services.chat_runs.resume(run_id)
        return len(queued)

    def events(self, run_id: str) -> list[tuple[str, dict]]:
        text = self.client.get(f"/v1/runs/{run_id}/events?external_user_id=an", headers=self.key).text
        return [(kind, data) for _, kind, data in sse(text) if kind != "ping"]


@pytest.fixture
def world(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Waiting:
    monkeypatch.setattr("controllers.v1.chat._blocking_seconds", lambda _: 0)
    return Waiting(client)


def test_the_model_answers_from_the_result(world: Waiting) -> None:
    run_id = world.start()
    waiting = world.chat(run_id)
    [run] = world.runs()
    assert (waiting["status"], waiting["input_required"], run["status"]) == ("waiting", [], "queued")
    assert world.client.get("/console/api/approvals").json()["approvals"] == []
    assert world.told == []

    assert world.finished(run["id"])["status"] == "succeeded"
    assert world.work() == 1

    assert world.chat(run_id)["status"] == "succeeded"
    assert '"status": "succeeded"' in world.told[0]
    assert '"refund": "A-7 for an"' in world.told[0]
    assert len(world.runs()) == 1


def test_the_stream_stays_open_and_announces_the_tool_once(world: Waiting) -> None:
    run_id = world.start()
    world.finished(world.runs()[0]["id"])
    world.work()

    kinds = [kind for kind, _ in world.events(run_id)]

    assert "input_required" not in kinds
    assert (kinds.count("tool_call_started"), kinds.count("tool_call_finished")) == (1, 1)
    assert kinds[-1] == "message_end"


def test_a_workflow_that_ended_before_the_pause_was_stored_still_wakes_the_chat(world: Waiting) -> None:
    approvals = world.services.approvals
    pause = approvals.store.pause

    def late(*given) -> bool:
        world.finished(world.runs()[0]["id"])
        assert world.resumes.queued == []
        return pause(*given)

    store = type("Late", (), {"__getattr__": lambda _, name: getattr(approvals.store, name)})()
    store.pause = late
    world._use(replace(approvals, store=store))

    run_id = world.start()

    assert world.work() == 1
    assert world.chat(run_id)["status"] == "succeeded"
    assert '"status": "succeeded"' in world.told[0]


def test_the_minute_tick_makes_up_for_a_lost_wake_up(world: Waiting) -> None:
    run_id = world.start()
    runs = world.services.workflow_runs
    assert replace(runs, chats=None).advance(WorkflowRunId(UUID(world.runs()[0]["id"])))
    assert world.resumes.queued == []

    world.services.approvals.expire_due()
    world.services.approvals.expire_due()

    assert world.work() == 1
    assert world.chat(run_id)["status"] == "succeeded"


def test_too_slow_a_workflow_goes_on_without_the_chat(world: Waiting) -> None:
    run_id = world.start()
    world.at(timedelta(seconds=299))
    assert world.services.approvals.expire_due() == []
    world.at(timedelta(seconds=301))
    world.services.approvals.expire_due()

    assert world.work() == 1

    assert '"status": "running"' in world.told[0]
    assert (world.chat(run_id)["status"], world.runs()[0]["status"]) == ("succeeded", "queued")
    world.finished(world.runs()[0]["id"])
    assert world.resumes.queued == []


@pytest.mark.parametrize(
    ("step", "told", "secret"),
    [
        (
            node("bad", "http_request", url="http://10.0.0.5/refunds", method="GET"),
            "workflow_failed",
            "10.0.0.5",
        ),
        (node("bad", "stop_error", code="late", message="The return window has closed."), "window has closed", "late"),
    ],
)
def test_a_failure_hides_the_step_error(world: Waiting, step: dict, told: str, secret: str) -> None:
    nodes = [node("start", "start", inputs=INPUTS), step]
    world.publish(nodes, [edge("start", "bad")], world.workflow)
    world.start()

    assert world.finished(world.runs()[0]["id"])["status"] == "failed"
    world.work()

    assert told in world.told[0]
    assert "workflow_failed" in world.told[0]
    assert secret not in world.told[0]


def test_a_stopped_workflow_wakes_the_chat(world: Waiting) -> None:
    world.start()
    run = world.runs()[0]["id"]
    assert world.client.post(f"/console/api/workflows/runs/{run}/stop", headers=world.csrf).status_code in (202, 204)
    assert world.work() == 1
    assert "workflow_stopped" in world.told[0]


def test_an_approved_call_starts_and_then_waits(client: TestClient) -> None:
    world = Waiting(client, mode="approval")
    asked = world.ask()
    assert (asked["status"], world.runs()) == ("waiting", [])
    [request] = client.get("/console/api/approvals").json()["approvals"]
    path = f"/console/api/approvals/{request['id']}/decision"
    assert client.post(path, json={"decision": "approve"}, headers=world.csrf).status_code == 200

    assert world.work() == 1
    assert (world.chat(asked["run_id"])["status"], len(world.runs())) == ("waiting", 1)
    world.finished(world.runs()[0]["id"])
    assert world.work() == 1

    assert '"status": "succeeded"' in world.told[0]
    assert len(world.runs()) == 1


@pytest.mark.parametrize(("on_stop", "status"), [("stop", "stopped"), ("keep", "queued")])
def test_stopping_the_chat(client: TestClient, monkeypatch: pytest.MonkeyPatch, on_stop: str, status: str) -> None:
    monkeypatch.setattr("controllers.v1.chat._blocking_seconds", lambda _: 0)
    world = Waiting(client, on_stop=on_stop)
    run_id = world.start()

    stopped = client.post(f"/v1/runs/{run_id}/stop?external_user_id=an", headers=world.key)

    assert stopped.status_code == 202
    assert (world.chat(run_id)["status"], world.runs()[0]["status"]) == ("stopped", status)
    if status == "queued":
        world.finished(world.runs()[0]["id"])
    assert world.resumes.queued == []


def test_a_tool_turned_off_meanwhile_says_the_job_was_started(world: Waiting) -> None:
    run_id = world.start()
    world.turn(world.workflow, on=False)
    world.finished(world.runs()[0]["id"])
    world.work()
    assert world.chat(run_id)["status"] == "succeeded"
    assert "was started" in world.told[0]


def test_a_worker_that_dies_while_continuing_starts_nothing_twice(world: Waiting) -> None:
    run_id = world.start()
    world.finished(world.runs()[0]["id"])
    worker = world.services.chat_runs
    world.resumes.queued.clear()

    class Dying:
        def run(self, *_: object) -> None:
            raise WorkerDiedError

    with pytest.raises(WorkerDiedError):
        replace(worker, model=Dying()).resume(RunId(UUID(run_id)))  # pyrefly: ignore[bad-argument-type]
    assert worker.resume(RunId(UUID(run_id)))

    assert '"status": "succeeded"' in world.told[0]
    assert len(world.runs()) == 1


def test_an_answer_cannot_be_given_to_a_waiting_workflow(world: Waiting) -> None:
    run_id = world.start()
    [request] = world.services.approvals.store.open_requests(RunId(UUID(run_id)))
    path = f"/v1/runs/{run_id}/inputs/{request.id}?external_user_id=an"
    refused = world.client.post(path, json={"action": "accept"}, headers=world.key)
    assert refused.status_code == 404
    assert world.runs()[0]["status"] == WorkflowRunStatus.QUEUED


def test_the_wait_has_bounds(world: Waiting) -> None:
    for wait in ("4", "999999999"):
        body = {"settings": {**RESULT, "wait_seconds": wait}}
        assert world.client.patch(f"{world.attached}/{TOOL}", json=body, headers=world.csrf).status_code == 422


def test_deleting_the_conversation_stops_the_workflow_it_waits_for(world: Waiting) -> None:
    run_id = world.start()
    conversation = world.chat(run_id)["conversation_id"]

    path = f"/v1/conversations/{conversation}?external_user_id=an"
    assert world.client.delete(path, headers=world.key).status_code == 204

    assert world.runs()[0]["status"] == "stopped"
