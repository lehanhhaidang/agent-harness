"""A chat message starts a workflow (spec W10-10): real PostgreSQL and Redis, a fake chat platform.

Nothing runs by itself: `work` moves what is queued, through the same function as the Celery task.
"""

from dataclasses import dataclass, field, replace
from datetime import timedelta
from itertools import count
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from adapters.workflows.steps import ConnectionWorkflowChannels
from enums.channels import ChannelReceiveMode
from extensions.application_services import ApplicationServices
from libs.caller import DeploymentId
from services.channels.chat import NOT_ALLOWED_REPLY
from services.channels.contracts import InboundMessage
from services.chat.contracts import RunId
from services.workflows.chats import BUSY_REPLY, UNAVAILABLE_REPLY
from services.workflows.run_contracts import WorkflowRunId
from tasks.chat import answer_message
from tests.fakes.channels import FAKE_CHANNEL, FakeChannelCatalog, FakeChannelPlugin
from tests.integration.controllers.test_console_auth import run_setup, sign_in
from tests.integration.controllers.test_workflow_runs import BASE, edge, node

ECHO = [
    node("start", "start", chat={}),
    node("end", "end", outputs=[{"name": "said", "value": "You said {{start.message.text}}"}]),
]
REPLYING = [
    node("start", "start", chat={}),
    node("reply", "reply", message="Got {{start.message.text}}"),
    node("end", "end", outputs=[{"name": "said", "value": "Not this"}]),
]
UPDATES = count(1)


@dataclass
class Platform(FakeChannelPlugin):
    name: str = "telegram"

    @property
    def manifest(self):
        modes = (*FAKE_CHANNEL.receive_modes, ChannelReceiveMode.GATEWAY)
        return replace(FAKE_CHANNEL, name=self.name, receive_modes=modes)


@dataclass
class Held:
    """Keeps what is queued until the test moves it."""

    ids: list[Any] = field(default_factory=list)

    def enqueue(self, run_id: Any) -> None:
        self.ids.append(run_id)

    def take(self) -> list[Any]:
        taken, self.ids[:] = list(self.ids), []
        return taken


class World:
    def __init__(self, client: TestClient, channel: str = "telegram") -> None:
        run_setup(client)
        self.client, self.csrf = client, {"X-CSRF-Token": sign_in(client)}
        self.platform, self.messages, self.runs_queue = Platform(name=channel), Held(), Held()
        services = self.services
        connections = replace(services.connections, catalog=FakeChannelCatalog(self.platform))
        answers = replace(services.workflow_chats.answers, queue=self.messages, deliver=self._deliver)
        replies: Any = services.workflow_runs.steps.chats
        channels = ConnectionWorkflowChannels(connections)
        steps = replace(services.workflow_runs.steps, channels=channels, chats=replace(replies, answers=answers))
        runs = replace(services.workflow_runs, queue=self.runs_queue, steps=steps, answers=answers)
        current: Any = services.deployments.channel_hooks
        hooks = replace(current, connections=connections)
        deployments = replace(services.deployments, channel_hooks=hooks)
        questions = replace(services.workflow_chats.questions, continue_after=runs.continue_after)
        chats = replace(services.workflow_chats, runs=runs, answers=answers, questions=questions)
        chat = replace(services.chat, queue=self.messages, workflows=chats.stop)
        client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
            services,
            connections=connections,
            deployments=deployments,
            chat=chat,
            channel_chat=replace(services.channel_chat, connections=connections, chat=chat, questions=questions),
            workflow_runs=runs,
            workflow_chats=chats,
            workflow_bots=replace(services.workflow_bots, deployments=deployments, connections=connections),
        )

    @property
    def services(self) -> ApplicationServices:
        return self.client.app.state.services  # pyrefly: ignore[missing-attribute]

    def _deliver(self, run_id: RunId) -> None:
        self.services.channel_chat.deliver(run_id)

    @property
    def sent(self) -> list[str]:
        return [text for _, text in self.platform.sent]

    def publish(self, nodes: list[dict], workflow_id: str | None = None) -> str:
        if workflow_id is None:
            created = self.client.post(BASE, json={"name": f"Bot {uuid4().hex[:6]}"}, headers=self.csrf)
            workflow_id = created.json()["id"]
        edges = [edge(a["key"], z["key"]) for a, z in zip(nodes, nodes[1:], strict=False)]
        path = f"{BASE}/{workflow_id}"
        graph = {"version": 1, "nodes": nodes, "edges": edges}
        saved = self.client.put(f"{path}/draft", json={"graph": graph}, headers=self.csrf)
        assert saved.json()["problems"] == [], saved.json()
        assert self.client.post(f"{path}/publish", json={}, headers=self.csrf).status_code == 201
        self.enable(workflow_id, on=True)
        return workflow_id

    def enable(self, workflow_id: str, *, on: bool) -> None:
        done = self.client.put(f"{BASE}/{workflow_id}/enabled", json={"enabled": on}, headers=self.csrf)
        assert done.status_code == 200, done.text

    def connection(self, name: str = "news") -> str:
        body = {"channel": self.platform.name, "name": name, "credentials": {"token": f"good-{name}-0123456789"}}
        created = self.client.post("/console/api/connections", json=body, headers=self.csrf)
        assert created.status_code == 201, created.text
        return created.json()["id"]

    def connect(self, workflow_id: str, connection_id: str | None = None, **body: Any) -> Any:
        body = {"connection_id": connection_id or self.connection(), "access_mode": "anyone", **body}
        return self.client.post(f"{BASE}/{workflow_id}/chats", json=body, headers=self.csrf)

    def bot(self, workflow_id: str, **body: Any) -> str:
        created = self.connect(workflow_id, **body)
        assert created.status_code == 201, created.text
        return created.json()["id"]

    def say(self, bot: str, text: str, sender: str = "42") -> None:
        message = InboundMessage(
            f"u{next(UPDATES)}", sender, "private", "Dang", sender, "Dang", "dang" if sender == "42" else None, text
        )
        self.services.channel_chat.handle_message(DeploymentId(UUID(bot)), message)

    def hear(self) -> int:
        """Handle the queued messages; the runs they start stay queued."""
        taken = self.messages.take()
        for run_id in taken:
            answer_message(self.services, run_id)
        return len(taken)

    def move(self) -> int:
        """Move the queued runs."""
        taken = self.runs_queue.take()
        for run_id in taken:
            assert self.services.workflow_runs.advance(WorkflowRunId(run_id))
        return len(taken)

    def work(self) -> None:
        while self.hear() + self.move():
            pass

    def history(self, workflow_id: str) -> list[dict]:
        return self.client.get(f"{BASE}/{workflow_id}/runs").json()

    def run(self, run_id: str) -> dict:
        return self.client.get(f"{BASE}/runs/{run_id}").json()

    def message(self, run_id: str) -> dict:
        """`start.message` of a run."""
        return next(n for n in self.run(run_id)["nodes"] if n["key"] == "start")["outputs"]["message"]


@pytest.fixture
def world(client: TestClient) -> World:
    return World(client)


def test_a_message_starts_the_workflow_and_its_end_answers(world: World) -> None:
    workflow = world.publish(ECHO)
    bot = world.bot(workflow)

    world.say(bot, "hello")
    world.work()

    assert world.platform.sent == [("42", "md:You said hello")]
    [run] = world.history(workflow)
    assert (run["trigger"], run["status"]) == ("chat", "succeeded")
    message = world.message(run["id"])
    assert (message["text"], message["command"], message["channel"]) == ("hello", None, "telegram")
    assert message["chat_kind"] == "private"
    assert message["sender"] == {"id": "42", "name": "Dang", "username": "dang", "verified": False}


def test_a_command_and_the_messages_before_it(world: World) -> None:
    workflow = world.publish([node("start", "start", chat={"history": 3}), ECHO[1]])
    bot = world.bot(workflow)
    for text in ("one", "two", "/price@news_bot 5"):
        world.say(bot, text)
        world.work()

    third, second, first = (world.message(run["id"]) for run in world.history(workflow))
    assert first["history"] == []
    assert second["history"] == [{"role": "user", "text": "one"}, {"role": "assistant", "text": "You said one"}]
    assert (third["command"], third["args"]) == ("price", "5")
    assert [said["text"] for said in third["history"]] == ["You said one", "two", "You said two"]


def test_a_reply_step_answers_instead_of_end(world: World) -> None:
    bot = world.bot(world.publish(REPLYING))
    world.say(bot, "hello")
    world.work()
    assert world.sent == ["md:Got hello"]


def test_a_failed_run_says_the_admins_sentence_only(world: World) -> None:
    nodes = [
        node("start", "start", chat={"failed_text": "Try later."}),
        node("bad", "http_request", url="http://127.0.0.1/x", method="GET"),
        node("end", "end", outputs=[{"name": "a", "value": "b"}]),
    ]
    workflow = world.publish(nodes)
    world.say(world.bot(workflow), "hello")
    world.work()
    assert world.sent == ["Try later."]
    assert world.history(workflow)[0]["status"] == "failed"


def test_a_run_stopped_by_an_admin_lets_the_next_message_in(world: World) -> None:
    workflow = world.publish(ECHO)
    bot = world.bot(workflow)
    world.say(bot, "one")
    world.hear()
    world.say(bot, "two")
    world.hear()
    [run] = world.history(workflow)

    assert world.client.post(f"{BASE}/runs/{run['id']}/stop", headers=world.csrf).status_code == 204
    world.work()

    assert len(world.sent) == 2
    assert world.sent[-1] == "md:You said two"


def test_messages_wait_for_the_one_before_them(world: World) -> None:
    workflow = world.publish(ECHO)
    bot = world.bot(workflow)
    for text in ("one", "two", "three"):
        world.say(bot, text)
    world.say(bot, "other", sender="43")
    world.hear()
    assert len(world.history(workflow)) == 2  # one for each person

    world.work()

    mine = [text for chat, text in world.platform.sent if chat == "42"]
    assert mine == ["md:You said one", "md:You said two", "md:You said three"]


def test_more_messages_than_the_queue_holds_are_refused(world: World) -> None:
    nodes = [node("start", "start", chat={"queue_limit": 1}), ECHO[1]]
    bot = world.bot(world.publish(nodes))
    for text in ("one", "two", "three"):
        world.say(bot, text)
    world.hear()
    assert world.sent == [BUSY_REPLY]
    world.work()
    assert world.sent[1:] == ["md:You said one", "md:You said two"]


@pytest.mark.parametrize(("on_busy", "runs", "sent"), [("skip", 1, [BUSY_REPLY]), ("parallel", 2, [])])
def test_other_ways_when_busy(world: World, on_busy: str, runs: int, sent: list[str]) -> None:
    workflow = world.publish([node("start", "start", chat={"on_busy": on_busy}), ECHO[1]])
    bot = world.bot(workflow)
    world.say(bot, "one")
    world.say(bot, "two")
    world.hear()
    assert (len(world.history(workflow)), world.sent) == (runs, sent)


def test_a_task_delivered_twice_starts_one_run_and_answers_once(world: World) -> None:
    workflow = world.publish(ECHO)
    world.say(world.bot(workflow), "one")
    [run_id] = world.messages.take()
    answer_message(world.services, run_id)
    answer_message(world.services, run_id)
    assert len(world.history(workflow)) == 1
    world.work()
    answer_message(world.services, run_id)
    world.work()
    assert world.sent == ["md:You said one"]


def test_the_minute_tick_answers_for_a_worker_that_died(world: World) -> None:
    workflow = world.publish(ECHO)
    bot = world.bot(workflow)
    world.say(bot, "one")
    world.hear()
    world.say(bot, "two")
    world.hear()
    runs = world.services.workflow_runs
    [run_id] = world.runs_queue.take()
    assert replace(runs, answers=None).advance(run_id)
    assert world.sent == []

    replace(runs, clock=lambda: runs.clock() + timedelta(minutes=10)).fire_schedules()
    world.work()

    assert world.sent == ["md:You said one", "md:You said two"]


def test_a_workflow_that_is_off_says_so(world: World) -> None:
    workflow = world.publish(ECHO)
    bot = world.bot(workflow)
    world.enable(workflow, on=False)
    world.say(bot, "one")
    world.work()
    world.publish([node("start", "start"), ECHO[1] | {"settings": {"outputs": []}}], workflow)
    world.say(bot, "two")
    world.work()
    assert world.sent == [UNAVAILABLE_REPLY, UNAVAILABLE_REPLY]


def test_a_reply_does_not_reach_someone_who_may_no_longer_write(world: World) -> None:
    workflow = world.publish(REPLYING)
    bot = world.bot(workflow)
    world.say(bot, "one")
    world.hear()
    body = {"access_mode": "allowlist", "allowed_users": [{"id": "7"}]}
    path = f"{BASE}/{workflow}/chats/{bot}"
    assert world.client.patch(path, json=body, headers=world.csrf).status_code == 200

    world.work()
    [run] = world.history(workflow)
    failed = next(n for n in world.run(run["id"])["nodes"] if n["key"] == "reply")
    assert failed["error_code"] == "chat_closed"
    world.platform.sent.clear()
    world.say(bot, "two")
    assert world.sent == [NOT_ALLOWED_REPLY]


def test_a_child_workflow_replies_to_the_same_chat(world: World) -> None:
    child = world.publish([node("start", "start"), node("reply", "reply", message="From {{start.message.text}}")])
    version = world.client.get(f"{BASE}/{child}").json()["published_version"]
    nodes = [
        node("start", "start", chat={}),
        node("call", "execute_workflow", workflow_id=child, version=version),
        node("reply", "reply", message="Done"),
    ]
    world.say(world.bot(world.publish(nodes)), "one")
    world.work()
    assert world.sent == ["md:From one", "md:Done"]


# ---------- the admin's side ----------


def test_who_may_write_must_be_chosen(world: World) -> None:
    workflow = world.publish(ECHO)
    path = f"{BASE}/{workflow}/chats"
    body = {"connection_id": world.connection()}
    assert world.client.post(path, json=body, headers=world.csrf).status_code == 422
    assert world.client.get(path).json() == []


def test_the_bot_starts_with_the_chosen_people(world: World) -> None:
    workflow = world.publish(ECHO)
    created = world.connect(
        workflow, access_mode="allowlist", allowed_users=[{"id": "7", "name": "An"}], welcome_message="Hi!"
    ).json()
    assert created["enabled"] is True
    settings = created["channel_settings"]
    assert (settings["access_mode"], settings["allowed_users"][0]["id"], settings["welcome_message"]) == (
        "allowlist",
        "7",
        "Hi!",
    )
    assert [bot["id"] for bot in world.client.get(f"{BASE}/{workflow}/chats").json()] == [created["id"]]


def test_one_bot_serves_one_workflow(world: World) -> None:
    connection = world.connection()
    world.bot(world.publish(ECHO), connection_id=connection)
    refused = world.connect(world.publish(ECHO), connection_id=connection)
    assert (refused.status_code, refused.json()["code"]) == (409, "channel_connection_in_use")


def test_the_agent_behind_a_bot_is_shown_nowhere(world: World) -> None:
    workflow = world.publish(ECHO)
    created = world.connect(workflow).json()
    client = world.client
    assert client.get("/console/api/apps").json() == []
    assert client.get(f"/console/api/apps/{created['app_id']}").status_code == 404
    assert client.get(f"/console/api/apps/{created['app_id']}/deployments").status_code == 404


def test_a_bot_of_another_workflow_is_not_found(world: World) -> None:
    bot = world.bot(world.publish(ECHO))
    other = world.publish(ECHO)
    path = f"{BASE}/{other}/chats/{bot}"
    assert world.client.patch(path, json={"enabled": False}, headers=world.csrf).status_code == 404
    assert world.client.delete(path, headers=world.csrf).status_code == 404


def test_removing_a_bot_frees_its_connection(world: World) -> None:
    workflow, connection = world.publish(ECHO), world.connection()
    bot = world.bot(workflow, connection_id=connection)
    assert world.client.delete(f"{BASE}/{workflow}/chats/{bot}", headers=world.csrf).status_code == 204
    assert world.client.get(f"{BASE}/{workflow}/chats").json() == []
    world.bot(workflow, connection_id=connection)


def test_deleting_the_workflow_disconnects_its_bots(world: World) -> None:
    workflow, connection = world.publish(ECHO), world.connection()
    world.bot(workflow, connection_id=connection)
    assert world.client.delete(f"{BASE}/{workflow}", headers=world.csrf).status_code == 204
    world.bot(world.publish(ECHO), connection_id=connection)
    [listed] = world.client.get("/console/api/connections").json()
    assert len(listed["used_by"]) == 1


def test_a_test_of_the_draft_takes_a_message(world: World) -> None:
    workflow = world.publish(REPLYING)
    path = f"{BASE}/{workflow}"
    body: dict[str, Any] = {
        "expected_draft_updated_at": world.client.get(path).json()["draft_updated_at"],
        "message": "/btc 5",
    }
    plan = world.client.post(f"{path}/test-plan", json=body, headers=world.csrf).json()
    body |= {"plan_id": plan["plan_id"], "confirm_actions": True}
    started = world.client.post(f"{path}/test-run", json=body, headers=world.csrf)
    assert started.status_code == 202, started.text
    world.work()
    steps = {n["key"]: n for n in world.run(started.json()["run_id"])["nodes"]}
    message = steps["start"]["outputs"]["message"]
    assert (message["command"], message["args"], message["channel"]) == ("btc", "5", "test")
    assert (steps["reply"]["outputs"]["message"], world.sent) == ("Got /btc 5", [])
