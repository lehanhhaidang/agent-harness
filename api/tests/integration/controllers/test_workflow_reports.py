"""A background workflow reports to the conversation (spec W10-03b): real PostgreSQL and Redis, a scripted model."""

from dataclasses import replace
from datetime import timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelResponse, UserPromptPart

from services.workflows.run_contracts import WorkflowRunId
from tests.integration.controllers.test_workflow_results import INPUTS, Waiting
from tests.integration.controllers.test_workflow_runs import edge, node
from tests.integration.controllers.test_workflow_tools import TOOL

ON = {"reply": "started", "notify": "on"}


class Reporting(Waiting):
    def set(self, **settings: str) -> None:
        body = {"settings": settings}
        saved = self.client.patch(f"{self.attached}/{TOOL}", json=body, headers=self.csrf)
        assert saved.status_code == 200, saved.text

    def said(self, conversation_id: str) -> list[tuple[str, str]]:
        path = f"/v1/conversations/{conversation_id}/messages?external_user_id=an"
        return [(m["query"], m["answer"]) for m in self.client.get(path, headers=self.key).json()["messages"]]


@pytest.fixture
def world(client: TestClient) -> Reporting:
    world = Reporting(client)
    world.set(**ON)
    return world


def test_the_result_is_posted_once_and_the_next_turn_knows_it(world: Reporting) -> None:
    answer = world.ask()
    conversation = answer["conversation_id"]
    assert "posted here" in world.told[0]
    run_id = world.runs()[0]["id"]
    assert world.said(conversation) == [("Refund A-7", "Done.")]

    world.finished(run_id)
    world.finished(run_id)
    world.services.workflow_runs.fire_schedules()

    assert world.said(conversation) == [("Refund A-7", "Done."), ("", "refund: A-7 for an")]
    body = {"query": "And now?", "external_user_id": "an", "conversation_id": conversation}
    assert world.client.post("/v1/chat/messages", json=body, headers=world.key).status_code == 200
    questions = [p.content for m in world.seen for p in m.parts if isinstance(p, UserPromptPart)]
    answers = [m.text for m in world.seen if isinstance(m, ModelResponse) and m.text]
    assert questions == ["Refund A-7", "And now?"]
    assert "refund: A-7 for an" in (answers[-1] or "")


def test_nothing_is_posted_unless_the_admin_asks_for_it(world: Reporting) -> None:
    world.set(reply="started")
    conversation = world.ask()["conversation_id"]
    world.finished(world.runs()[0]["id"])
    assert len(world.said(conversation)) == 1


def test_the_admin_writes_the_text(world: Reporting) -> None:
    world.set(**ON, notify_text="Refund ready: {{refund}}{{ nothing }}.")
    conversation = world.ask()["conversation_id"]
    world.finished(world.runs()[0]["id"])
    assert world.said(conversation)[-1] == ("", "Refund ready: A-7 for an.")


def test_a_failure_posts_the_fixed_sentence(world: Reporting) -> None:
    bad = node("bad", "http_request", url="http://10.0.0.5/refunds", method="GET")
    world.publish([node("start", "start", inputs=INPUTS), bad], [edge("start", "bad")], world.workflow)
    world.set(**ON, notify_failed_text="Sorry, that did not work.")
    conversation = world.ask()["conversation_id"]
    world.finished(world.runs()[0]["id"])
    assert world.said(conversation)[-1] == ("", "Sorry, that did not work.")


def test_a_result_the_model_received_is_not_posted(world: Reporting, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("controllers.v1.chat._blocking_seconds", lambda _: 0)
    world.set(reply="result", notify="on")
    chat = world.chat(world.start())
    world.finished(world.runs()[0]["id"])
    world.work()
    assert '"status": "succeeded"' in world.told[0]
    assert len(world.said(chat["conversation_id"])) == 1


def test_a_result_that_came_too_late_is_posted(world: Reporting, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("controllers.v1.chat._blocking_seconds", lambda _: 0)
    world.set(reply="result", notify="on")
    chat = world.chat(world.start())
    world.at(timedelta(seconds=301))
    world.services.approvals.expire_due()
    world.work()
    assert "posted here" in world.told[0]

    world.finished(world.runs()[0]["id"])

    assert world.said(chat["conversation_id"])[-1] == ("", "refund: A-7 for an")


def test_a_result_that_came_between_the_timeout_and_the_answer_is_told_once(
    world: Reporting, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("controllers.v1.chat._blocking_seconds", lambda _: 0)
    world.set(reply="result", notify="on")
    chat = world.chat(world.start())
    world.at(timedelta(seconds=301))
    world.services.approvals.expire_due()
    world.finished(world.runs()[0]["id"])
    world.work()
    assert '"status": "succeeded"' in world.told[0]
    assert len(world.said(chat["conversation_id"])) == 1


def test_the_minute_tick_posts_what_a_dead_worker_did_not(world: Reporting) -> None:
    conversation = world.ask()["conversation_id"]
    runs = world.services.workflow_runs
    assert replace(runs, posts=None).advance(WorkflowRunId(UUID(world.runs()[0]["id"])))
    assert len(world.said(conversation)) == 1

    replace(runs, clock=lambda: runs.clock() + timedelta(minutes=10)).fire_schedules()
    replace(runs, clock=lambda: runs.clock() + timedelta(minutes=10)).fire_schedules()

    assert len(world.said(conversation)) == 2


def test_a_deleted_conversation_gets_nothing(world: Reporting) -> None:
    conversation = world.ask()["conversation_id"]
    path = f"/v1/conversations/{conversation}?external_user_id=an"
    assert world.client.delete(path, headers=world.key).status_code == 204
    assert world.finished(world.runs()[0]["id"])["status"] == "succeeded"
    assert world.services.workflow_runs.runs.unreported(world.services.workflow_runs.clock(), 10) == []


def test_a_posted_message_is_not_counted_as_a_question(world: Reporting) -> None:
    world.ask()
    usage = f"/console/api/apps/{world.app['id']}/usage"
    before = world.client.get(usage).json()
    world.finished(world.runs()[0]["id"])
    assert world.client.get(usage).json() == before
