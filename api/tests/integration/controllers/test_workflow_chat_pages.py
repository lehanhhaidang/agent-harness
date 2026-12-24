"""A workflow answers on Discord, the widget, and the API (spec W10-12): real PostgreSQL and Redis."""

import json
from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from libs.caller import DeploymentId
from services.channels.chat import EXPIRED_BUTTON_REPLY
from services.channels.contracts import InboundButtonPress, InboundMessage
from services.chat.contracts import RunId
from services.chat.service import LATEST_CONVERSATION
from services.workflows.chats import BUSY_REPLY, UNAVAILABLE_REPLY
from tests.integration.controllers.test_widget_chat import HOST_ORIGIN, widget_token
from tests.integration.controllers.test_workflow_chats import ECHO, REPLYING, UPDATES, World
from tests.integration.controllers.test_workflow_questions import asking, ticks
from tests.integration.controllers.test_workflow_runs import BASE, node

V1 = "/v1/chat/messages"
WAITS_FOR_ADMIN = [
    node("start", "start", chat={}),
    node("ask", "ask", kind="confirm", message="Go?", wait_hours=1),
    node("end", "end", outputs=[{"name": "said", "value": "Done"}]),
]


@dataclass
class AtOnce:
    """A queue whose worker is done before the caller goes on."""

    world: World

    def enqueue(self, run_id: Any) -> None:
        self.world.messages.enqueue(run_id)
        self.world.work()


@dataclass
class Server:
    """A server with an API key of the workflow's deployment."""

    world: World
    deployment: dict
    key: dict

    @property
    def auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.key['secret']}"}

    def ask(self, text: str, **body: Any) -> Any:
        """A blocking call; its runs are worked on before it waits."""
        self.at_once(on=True)
        body = {"query": text, "external_user_id": "u1", "conversation_id": "latest", **body}
        answered = self.world.client.post(V1, json=body, headers=self.auth)
        self.at_once(on=False)
        return answered

    def at_once(self, *, on: bool) -> None:
        services = self.world.services
        queue = AtOnce(self.world) if on else self.world.messages
        app: Any = self.world.client.app
        app.state.services = replace(services, chat=replace(services.chat, queue=queue))

    def start(self, text: str) -> RunId:
        """Queue a message without working on it."""
        services = self.world.services
        admitted = services.api_admission.admit(self.key["secret"], external_user_id="u1", user_token=None)
        return services.chat.start(admitted.caller, LATEST_CONVERSATION, text).run_id

    def state(self, run_id: Any) -> dict:
        params = {"external_user_id": "u1"}
        return self.world.client.get(f"/v1/runs/{run_id}", params=params, headers=self.auth).json()

    def stop(self, run_id: Any) -> None:
        params = {"external_user_id": "u1"}
        stopped = self.world.client.post(f"/v1/runs/{run_id}/stop", params=params, headers=self.auth)
        assert stopped.status_code == 202, stopped.text


@pytest.fixture
def world(client: TestClient) -> World:
    return World(client)


def deployment(world: World, workflow: str, kind: str, **settings: Any) -> dict:
    body = {"kind": kind, "name": "Site"}
    created = world.client.post(f"{BASE}/{workflow}/chats/deployments", json=body, headers=world.csrf)
    assert created.status_code == 201, created.text
    assert created.json()["enabled"] is False
    path = f"/console/api/deployments/{created.json()['id']}"
    changed = world.client.patch(path, json={"enabled": True, **settings}, headers=world.csrf)
    assert changed.status_code == 200, changed.text
    return changed.json()


def server(world: World, workflow: str) -> Server:
    api = deployment(world, workflow, "api")
    body = {"name": "Key", "identity_mode": "server_key"}
    key = world.client.post(f"/console/api/deployments/{api['id']}/api-keys", json=body, headers=world.csrf)
    assert key.status_code == 201, key.text
    return Server(world, api, key.json())


# ---------- the API ----------


def test_the_api_gets_what_end_says(world: World) -> None:
    workflow = world.publish(ECHO)
    answered = server(world, workflow).ask("hello")
    assert answered.status_code == 200, answered.text
    assert (answered.json()["status"], answered.json()["answer"]) == ("succeeded", "You said hello")
    message = world.message(world.history(workflow)[0]["id"])
    assert (message["channel"], message["chat_kind"]) == ("api", None)
    assert message["sender"] == {"id": "u1", "name": None, "username": None, "verified": True}


def test_replies_are_streamed_and_end_adds_nothing(world: World) -> None:
    second = node("more", "reply", message="And more")
    api = server(world, world.publish([*REPLYING[:2], second, REPLYING[2]]))
    streamed = api.ask("hello", response_mode="streaming")
    frames = [json.loads(line[6:]) for line in streamed.text.splitlines() if line.startswith('data: {"')]
    assert "".join(f["text"] for f in frames if f["type"] == "text_delta") == "Got hello\n\nAnd more"
    assert api.state(frames[-1]["run_id"])["answer"] == "Got hello\n\nAnd more"


def test_a_question_ends_the_answer_and_the_next_message_gets_the_rest(world: World) -> None:
    workflow = world.publish(asking())
    api = server(world, workflow)
    assert api.ask("buy").json()["answer"] == "How much?"
    assert api.ask("five").json()["answer"] == "five/"
    assert [run["status"] for run in world.history(workflow)] == ["succeeded"]


def test_two_questions_each_end_one_answer(world: World) -> None:
    first, second = (node(key, "reply", message=f"{key}?", wait=True) for key in ("coin", "price"))
    end = node("end", "end", outputs=[{"name": "a", "value": "{{coin.answer}} at {{price.answer}}"}])
    api = server(world, world.publish([node("start", "start", chat={}), first, second, end]))
    assert [api.ask(text).json()["answer"] for text in ("alert", "BTC", "60")] == ["coin?", "price?", "BTC at 60"]


def test_what_comes_too_late_is_added_to_the_conversation(world: World) -> None:
    workflow = world.publish([node("start", "start", chat={"failed_text": "Too late."}), *asking()[1:]])
    api = server(world, workflow)
    conversation = api.ask("buy").json()["conversation_id"]
    ticks(world, 31)
    world.work()
    path = f"/v1/conversations/{conversation}/messages"
    stored = world.client.get(path, params={"external_user_id": "u1"}, headers=api.auth).json()["messages"]
    assert [(m["query"], m["answer"]) for m in stored] == [("buy", "How much?"), ("", "Too late.")]


def test_a_message_from_before_the_question_waits_for_it(world: World) -> None:
    workflow = world.publish(asking())
    api = server(world, workflow)
    first, second = api.start("buy"), api.start("sell")
    world.work()
    assert (api.state(first)["answer"], api.state(second)["status"]) == ("How much?", "pending")
    assert api.ask("five").json()["answer"] == "five/"
    assert api.state(second)["answer"] == "How much?"


def test_failures_have_a_code_and_the_admins_sentence(world: World) -> None:
    nodes = [
        node("start", "start", chat={"failed_text": "Try later."}),
        node("bad", "http_request", url="http://127.0.0.1/x", method="GET"),
        node("end", "end", outputs=[{"name": "a", "value": "b"}]),
    ]
    workflow = world.publish(nodes)
    api = server(world, workflow)
    failed = api.ask("hello")
    assert (failed.status_code, failed.json()["code"]) == (500, "workflow_failed")
    assert failed.json()["message"] == "Try later."
    assert api.state(failed.json()["run_id"])["answer"] == "Try later."

    world.enable(workflow, on=False)
    off = api.ask("hello")
    assert (off.status_code, off.json()["code"], off.json()["message"]) == (503, "not_configured", UNAVAILABLE_REPLY)


def test_a_busy_workflow_is_a_429(world: World) -> None:
    api = server(world, world.publish([node("start", "start", chat={"on_busy": "skip"}), *WAITS_FOR_ADMIN[1:]]))
    api.start("one")
    world.work()
    busy = api.ask("two")
    assert (busy.status_code, busy.json()["code"], busy.json()["message"]) == (429, "rate_limited", BUSY_REPLY)


def test_stopping_stops_the_workflow_and_what_it_waits_on(world: World) -> None:
    child = world.publish(WAITS_FOR_ADMIN)
    version = world.client.get(f"{BASE}/{child}").json()["published_version"]
    call = node("call", "execute_workflow", workflow_id=child, version=version)
    workflow = world.publish([node("start", "start", chat={}), call, WAITS_FOR_ADMIN[2]])
    api = server(world, workflow)
    run = api.start("go")
    world.work()
    assert api.state(run)["status"] == "running"
    api.stop(run)
    world.work()
    assert (api.state(run)["status"], api.state(run)["answer"]) == ("stopped", "")
    assert [world.history(w)[0]["status"] for w in (workflow, child)] == ["stopped", "stopped"]


def test_stopping_a_message_in_the_queue(world: World) -> None:
    workflow = world.publish(WAITS_FOR_ADMIN)
    api = server(world, workflow)
    first, second = api.start("one"), api.start("two")
    world.work()
    api.stop(second)
    world.work()
    assert [api.state(run)["status"] for run in (first, second)] == ["running", "stopped"]
    assert len(world.history(workflow)) == 1


# ---------- the widget ----------


def test_an_anonymous_visitor_of_the_widget(world: World) -> None:
    workflow = world.publish(ECHO)
    widget = deployment(world, workflow, "widget", anonymous_enabled=True, allowed_origins=[HOST_ORIGIN])
    auth = widget_token(world.client, {"app_code": widget["code"], "site_key": widget["site_key"]})
    Server(world, widget, {}).at_once(on=True)
    streamed = world.client.post("/widget/api/chat", json={"query": "hello"}, headers=auth).text
    assert "You said hello" in streamed
    message = world.message(world.history(workflow)[0]["id"])
    assert message["channel"] == "widget"
    assert message["sender"] == {"id": None, "name": None, "username": None, "verified": False}


# ---------- Discord ----------


def test_a_discord_server_keeps_people_and_channels_apart(client: TestClient) -> None:
    world = World(client, "discord")
    workflow = world.publish(asking(buttons=[[{"text": "Yes", "value": "yes"}]]))
    bot = DeploymentId(UUID(world.bot(workflow)))
    chat = world.services.channel_chat

    def say(text: str, *, mention: bool = True) -> None:
        seen = InboundMessage(f"u{next(UPDATES)}", "900", "channel", "Desk", "42", "Dang", "dang", text, mention)
        chat.handle_message(bot, seen)
        world.work()

    say("nobody asked", mention=False)
    assert world.sent == []
    say("buy")
    assert world.platform.sent == [("900", "md:How much?")]
    say("five", mention=False)
    assert world.history(workflow)[0]["status"] == "waiting"

    for sender in ("77", "42"):
        update = f"u{next(UPDATES)}"
        press = InboundButtonPress(update, "900", "1", sender, "Someone", "wq:yes", None, update, "channel")
        chat.handle_button(bot, press)
        world.work()
    assert world.platform.callbacks[0][1] == EXPIRED_BUTTON_REPLY
    assert world.platform.sent[1:] == [("900", "md:yes/yes")]


# ---------- the admin's side ----------


def test_the_deployment_routes_manage_what_a_workflow_offers(world: World) -> None:
    workflow = world.publish(ECHO)
    api, bot = deployment(world, workflow, "api"), world.bot(workflow)
    listed = world.client.get(f"{BASE}/{workflow}/chats").json()
    assert {d["kind"] for d in listed} == {"api", "channel"}
    assert world.client.get(f"/console/api/deployments/{api['id']}/rate-limits").status_code == 200
    assert world.client.delete(f"/console/api/deployments/{bot}", headers=world.csrf).status_code == 204
    assert world.client.get(f"/console/api/apps/{api['app_id']}/deployments").status_code == 404

    refused = world.client.post(
        f"{BASE}/{workflow}/chats/deployments", json={"kind": "standalone", "name": "Page"}, headers=world.csrf
    )
    assert refused.status_code == 422
    assert world.client.delete(f"{BASE}/{workflow}", headers=world.csrf).status_code == 204
    assert world.client.get(f"/console/api/deployments/{api['id']}/rate-limits").status_code == 404


def test_an_answer_that_comes_before_the_run_sleeps_wakes_it(world: World) -> None:
    """The answer is stored between sending the question and the run going to sleep."""
    workflow = world.publish(asking())
    bot = world.bot(workflow)
    world.say(bot, "buy")
    world.hear()
    runs = world.services.workflow_runs
    store = runs.runs
    real = store.wait_node

    class Racing:
        def __getattr__(self, name: str) -> Any:
            return getattr(store, name)

        def wait_node(self, *args: Any) -> None:
            world.say(bot, "five")
            world.hear()
            real(*args)

    [run_id] = world.runs_queue.take()
    later: list[Any] = []
    steps = replace(runs.steps, later=lambda run, seconds: later.append((run, seconds)))
    racing: Any = Racing()
    replace(runs, runs=racing, steps=steps).advance(run_id)
    assert [run for run, _ in later] == [run_id]
    runs.advance(run_id)
    world.work()
    assert world.sent == ["md:How much?", "md:five/"]
