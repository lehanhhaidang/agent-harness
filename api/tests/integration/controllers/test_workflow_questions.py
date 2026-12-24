"""A workflow asks the person chatting and waits (spec W10-11): real PostgreSQL and Redis, a fake chat platform."""

from dataclasses import replace
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from libs.caller import DeploymentId
from services.channels.chat import EXPIRED_BUTTON_REPLY, NEW_CONVERSATION_REPLY
from services.channels.contracts import InboundButtonPress, ValueButton
from services.workflows.contracts import WorkflowId
from services.workflows.run_contracts import NO_CALLER, AgentStart, WorkflowRunId
from tasks.chat import answer_message
from tests.integration.controllers.test_workflow_chats import ECHO, UPDATES, World
from tests.integration.controllers.test_workflow_runs import BASE, node

YES_NO = [[{"text": "Yes", "value": "yes"}, {"text": "No", "value": "no"}]]
SAID = [{"name": "said", "value": "{{ask.answer}}/{{ask.button}}"}]


def asking(**settings: Any) -> list[dict]:
    ask = node("ask", "reply", **{"message": "How much?", "wait": True, "wait_minutes": 30, **settings})
    return [node("start", "start", chat={}), ask, node("end", "end", outputs=SAID)]


def press(world: World, bot: str, data: str, message_id: str, sender: str = "42") -> str | None:
    """Press a button; returns what the platform shows about it."""
    update = f"u{next(UPDATES)}"
    pressed = InboundButtonPress(update, sender, message_id, sender, "Dang", data, callback_id=update)
    world.services.channel_chat.handle_button(DeploymentId(UUID(bot)), pressed)
    return dict(world.platform.callbacks).get(update)


def ticks(world: World, minutes: int) -> None:
    """The minute tick, this much later."""
    requests = world.services.workflow_requests
    continue_after = world.services.workflow_runs.continue_after
    late = replace(requests, clock=lambda: requests.clock() + timedelta(minutes=minutes), continue_after=continue_after)
    late.expire_due()


@pytest.fixture
def world(client: TestClient) -> World:
    return World(client)


def test_the_next_message_answers_and_starts_nothing(world: World) -> None:
    workflow = world.publish(asking())
    bot = world.bot(workflow)
    world.say(bot, "buy")
    world.work()
    assert world.sent == ["md:How much?"]
    assert world.history(workflow)[0]["status"] == "waiting"

    world.say(bot, "five")
    world.work()

    assert world.sent == ["md:How much?", "md:five/"]
    assert [run["status"] for run in world.history(workflow)] == ["succeeded"]


def test_two_questions_in_a_row_and_the_answers_stay_in_the_conversation(world: World) -> None:
    first, second = (node(key, "reply", message=f"{key}?", wait=True) for key in ("coin", "price"))
    end = node("end", "end", outputs=[{"name": "a", "value": "{{coin.answer}} at {{price.answer}}"}])
    workflow = world.publish([node("start", "start", chat={"history": 10}), first, second, end])
    bot = world.bot(workflow)
    for text in ("alert", "BTC", "60"):
        world.say(bot, text)
        world.work()
    assert world.sent == ["md:coin?", "md:price?", "md:BTC at 60"]

    world.say(bot, "again")
    world.hear()
    world.move()
    said = [line["text"] for line in world.message(world.history(workflow)[0]["id"])["history"]]
    assert [text for text in said if text in ("BTC", "60")] == ["BTC", "60"]


def test_a_button_answers_its_own_question_once(world: World) -> None:
    bot = world.bot(world.publish(asking(buttons=YES_NO)))
    world.say(bot, "one")
    world.work()
    [[yes, _]] = world.platform.messages[0].buttons
    assert isinstance(yes, ValueButton)
    assert press(world, bot, yes.data, "1", sender="77") == EXPIRED_BUTTON_REPLY
    assert press(world, bot, yes.data, "99") == EXPIRED_BUTTON_REPLY
    assert press(world, bot, yes.data, "1") is None
    world.work()
    assert world.sent == ["md:How much?", "md:yes/yes"]

    assert press(world, bot, yes.data, "1") == EXPIRED_BUTTON_REPLY
    world.work()
    assert len(world.sent) == 2


def test_typing_answers_a_question_with_buttons_too(world: World) -> None:
    bot = world.bot(world.publish(asking(buttons=YES_NO)))
    for text in ("buy", "maybe"):
        world.say(bot, text)
        world.work()
    assert world.sent[-1] == "md:maybe/"


def test_a_button_that_asks_nothing_starts_a_run(world: World) -> None:
    menu = node("menu", "reply", message="Menu", buttons=[[{"text": "Price", "value": "/price btc"}]])
    end = node("end", "end")
    workflow = world.publish([node("start", "start", chat={}), menu, end])
    bot = world.bot(workflow)
    world.say(bot, "hi")
    world.work()
    [[button]] = world.platform.messages[0].buttons
    assert isinstance(button, ValueButton)

    assert press(world, bot, button.data, "1") is None
    world.work()

    message = world.message(world.history(workflow)[0]["id"])
    assert (message["text"], message["button"], message["command"]) == ("/price btc", "/price btc", "price")


def test_a_menu_button_does_not_answer_an_open_question(world: World) -> None:
    menu = node("menu", "reply", message="Menu", buttons=[[{"text": "Again", "value": "again"}]])
    workflow = world.publish([node("start", "start", chat={"on_busy": "parallel"}), menu, *asking()[1:]])
    bot = world.bot(workflow)
    world.say(bot, "hi")
    world.work()
    press(world, bot, "wf:again", "1")
    world.work()
    assert [run["status"] for run in world.history(workflow)] == ["waiting", "waiting"]


def test_two_quick_presses_answer_once(world: World) -> None:
    """Both were accepted before a worker looked at the first."""
    workflow = world.publish(asking(buttons=YES_NO))
    bot = world.bot(workflow)
    world.say(bot, "buy")
    world.work()
    press(world, bot, "wq:yes", "1")
    press(world, bot, "wq:no", "1")
    world.work()
    assert sorted(world.sent) == sorted(["md:How much?", "md:yes/yes", EXPIRED_BUTTON_REPLY])
    assert len(world.history(workflow)) == 1


def test_nobody_answers_in_time(world: World) -> None:
    workflow = world.publish([node("start", "start", chat={"failed_text": "Too late."}), *asking()[1:]])
    bot = world.bot(workflow)
    world.say(bot, "buy")
    world.work()
    ticks(world, 29)
    world.work()
    assert world.history(workflow)[0]["status"] == "waiting"
    ticks(world, 31)
    world.work()
    assert world.sent == ["md:How much?", "Too late."]
    assert world.history(workflow)[0]["error_code"] == "no_answer"

    world.say(bot, "five")
    world.work()
    assert len(world.history(workflow)) == 2


def test_new_ends_the_question_quietly(world: World) -> None:
    workflow = world.publish(asking())
    bot = world.bot(workflow)
    world.say(bot, "buy")
    world.work()
    world.say(bot, "/new")
    world.work()
    assert world.sent == ["md:How much?", NEW_CONVERSATION_REPLY]
    assert world.history(workflow)[0]["error_code"] == "chat_restarted"


def test_a_question_of_a_stopped_run_takes_no_answer(world: World) -> None:
    workflow = world.publish(asking())
    bot = world.bot(workflow)
    world.say(bot, "buy")
    world.work()
    stopped = world.history(workflow)[0]["id"]
    assert world.client.post(f"{BASE}/runs/{stopped}/stop", headers=world.csrf).status_code < 300
    world.work()
    world.say(bot, "five")
    world.work()
    assert [run["status"] for run in world.history(workflow)] == ["waiting", "stopped"]


def test_an_answer_delivered_twice_counts_once(world: World) -> None:
    workflow = world.publish(asking())
    bot = world.bot(workflow)
    world.say(bot, "buy")
    world.work()
    world.say(bot, "five")
    [answer] = world.messages.take()
    for _ in range(2):
        answer_message(world.services, answer)
    world.work()
    answer_message(world.services, answer)
    world.work()
    assert (len(world.history(workflow)), world.sent) == (1, ["md:How much?", "md:five/"])


def test_a_message_that_was_waiting_is_not_an_answer(world: World) -> None:
    """It was written before the question was asked."""
    workflow = world.publish(asking())
    bot = world.bot(workflow)
    world.say(bot, "buy")
    world.say(bot, "sell")
    world.work()
    world.say(bot, "five")
    world.work()
    assert world.sent == ["md:How much?", "md:five/", "md:How much?"]


def test_another_person_does_not_answer(world: World) -> None:
    workflow = world.publish(asking())
    bot = world.bot(workflow)
    world.say(bot, "buy")
    world.work()
    world.say(bot, "five", sender="77")
    world.work()
    assert [run["status"] for run in world.history(workflow)] == ["waiting", "waiting"]


def test_admins_neither_see_nor_answer_it(world: World) -> None:
    workflow = world.publish(asking())
    world.say(world.bot(workflow), "buy")
    world.work()
    assert world.client.get("/console/api/workflow-requests").json() == []
    [ask] = [n for n in world.run(world.history(workflow)[0]["id"])["nodes"] if n["key"] == "ask"]
    path = f"/console/api/workflow-requests/{ask['outputs']['request_id']}"
    assert world.client.post(path, json={"action": "accept"}, headers=world.csrf).status_code == 404


def test_the_answer_reaches_a_workflow_an_agent_started(world: World) -> None:
    """Whoever owns the conversation, the message answers the run that asked in it."""
    owner = world.publish(ECHO)
    bot = world.bot(owner)
    world.say(bot, "hello")
    world.work()
    first = world.history(owner)[0]["id"]
    asks = world.publish([node("start", "start"), *asking()[1:]])
    run = world.services.workflow_runs.runs.load(WorkflowRunId(UUID(first)))
    assert run is not None
    origin = {"conversation_id": world.message(first)["conversation_id"]}
    start = AgentStart(run.workspace_id, WorkflowId(UUID(asks)), WorkflowRunId(uuid4()), {}, NO_CALLER, (), origin)
    world.services.workflow_runs.start_for_agent(start)
    world.work()
    world.say(bot, "five")
    world.work()
    assert world.sent == ["md:You said hello", "md:How much?"]
    assert world.history(asks)[0]["status"] == "succeeded"
    assert len(world.history(owner)) == 1


def test_a_test_run_does_not_wait(world: World) -> None:
    workflow = world.publish(asking())
    path = f"{BASE}/{workflow}"
    body: dict[str, Any] = {
        "expected_draft_updated_at": world.client.get(path).json()["draft_updated_at"],
        "message": "buy",
    }
    plan = world.client.post(f"{path}/test-plan", json=body, headers=world.csrf).json()
    body |= {"plan_id": plan["plan_id"], "confirm_actions": True}
    started = world.client.post(f"{path}/test-run", json=body, headers=world.csrf)
    assert started.status_code == 202, started.text
    world.work()
    assert (world.sent, world.history(workflow)[0]["status"]) == ([], "succeeded")
