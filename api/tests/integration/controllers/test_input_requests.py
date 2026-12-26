"""Input requests end to end (spec P4-01): real PostgreSQL and Redis, a scripted model, `ask_user`, and a built-in
tool that asks for a secret. Queued resumes are held back until a test runs them, as a worker would.
"""

import json
from collections.abc import AsyncIterator, Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from sqlalchemy import Engine, text

from adapters.agent_runtime.pydantic_ai_runner import PydanticAIChatRunner
from enums.approvals import InputKind
from extensions.application_services import ApplicationServices
from libs.caller import ChatCaller
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.chat.contracts import (
    InputAsk,
    RunRecord,
    RunTool,
    RunToolset,
    RunToolsets,
    ToolCall,
    ToolOutcome,
)
from services.retrieval.contracts import Requester
from tests.integration.controllers.test_approvals import HeldResumes
from tests.integration.controllers.test_v1_api import api_deployment, bearer, create_key, sign_in
from tests.integration.controllers.test_widget_chat import InlineQueue, ready_app, sse, widget_token

SECRET = "sk-TOP-SECRET-4242"
KEY_FORM = {
    "type": "object",
    "properties": {
        "provider": {"type": "string", "enum": ["openai", "openrouter"], "title": "Provider"},
        "api_key": {"type": "string", "format": "secret", "handler": "test_key", "title": "API key"},
    },
    "required": ["provider", "api_key"],
}
TEAMS = {
    "kind": "choose",
    "message": "Which team?",
    "options": [{"id": "sales", "label": "Sales"}, {"id": "hr", "label": "HR"}],
}


@dataclass
class KeyHandler:
    """A secret handler that keeps what it was given, and refuses `bad`."""

    stored: list[str] = field(default_factory=list)

    def store(self, caller: ChatCaller, run: RunRecord, value: str, values: Mapping[str, Any]) -> str | None:
        del caller, run
        assert values == {"provider": "openai"}
        if value == "bad":
            return "invalid_credential"
        self.stored.append(value)
        return None


@dataclass
class WithKeyTool:
    """The app's toolset plus `add_key`, a built-in tool that asks for a provider and its key first."""

    inner: RunToolsets
    made: list[ToolCall] = field(default_factory=list)

    @contextmanager
    def open(self, run: RunRecord, requester: Requester) -> Generator[RunToolset]:
        with self.inner.open(run, requester) as toolset:
            yield replace(toolset, tools=(*toolset.tools, self._tool()))

    def _tool(self) -> RunTool:
        def asks(call: ToolCall) -> InputAsk | None:
            return None if call.answer else InputAsk(InputKind.FORM, "Add a provider key", schema=KEY_FORM)

        def invoke(call: ToolCall) -> ToolOutcome:
            self.made.append(call)
            return ToolOutcome.ok(json.dumps(call.answer.for_model() if call.answer else None))

        parameters = {"type": "object", "properties": {}}
        return RunTool("add_key", "Add a provider key.", parameters, invoke, asks=asks)


class World:
    """An app that may use `ask_user`, chatted with through a `/v1` key."""

    def __init__(self, client: TestClient, tool: str = "ask_user", arguments: dict[str, Any] | None = None) -> None:
        self.client = client
        self.app = ready_app(client)
        self.csrf = sign_in(client)
        prompt = f"/console/api/apps/{self.app['id']}/prompt"
        client.put(f"{prompt}/draft", json={"content": "You help."}, headers=self.csrf)
        client.post(f"{prompt}/publish", headers=self.csrf)
        tools = f"/console/api/apps/{self.app['id']}/tools"
        self._post(tools, {"tool": "ask_user", "policy": {"mode": "allow"}})
        deployment = api_deployment(client, self.app, self.csrf)
        key = create_key(client, deployment, self.csrf, name="Bot", identity_mode="server_key")
        self.key = bearer(key)
        self.resumes = HeldResumes()
        self.handler = KeyHandler()
        self.key_tool = WithKeyTool(self.services.chat_runs.toolsets)  # pyrefly: ignore[bad-argument-type]
        self.told: list[str] = []
        """What the model read from its tool, per request after the first."""
        self._install(tool, arguments if arguments is not None else TEAMS)

    @property
    def services(self) -> ApplicationServices:
        return self.client.app.state.services  # pyrefly: ignore[missing-attribute]

    def _install(self, tool: str, arguments: dict[str, Any]) -> None:
        async def stream(messages: list[ModelMessage], _: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
            returns = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
            if not returns:
                yield "Let me ask. "
                yield {0: DeltaToolCall(tool, json_args=json.dumps(arguments), tool_call_id="c0")}
                return
            self.told.append(str(returns[-1].content))
            yield "Done."

        runner = PydanticAIChatRunner(
            lambda *_: FunctionModel(stream_function=stream), GuardedOutboundHttp(OutboundPolicy())
        )
        approvals = replace(self.services.approvals, queue=self.resumes, secrets={"test_key": self.handler})
        worker = replace(self.services.chat_runs, model=runner, pauses=approvals, toolsets=self.key_tool)
        chat = replace(self.services.chat, queue=InlineQueue(worker), pauses=approvals)
        self.client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
            self.services, chat=chat, chat_runs=worker, approvals=approvals
        )

    def _post(self, path: str, body: dict) -> dict:
        response = self.client.post(path, json=body, headers=self.csrf)
        assert response.status_code == 201, response.text
        return response.json()

    def ask(self) -> dict:
        body = {"query": "Help me.", "external_user_id": "an"}
        response = self.client.post("/v1/chat/messages", json=body, headers=self.key)
        assert response.status_code == 200, response.text
        return response.json()

    def run(self, run_id: str) -> dict:
        return self.client.get(f"/v1/runs/{run_id}?external_user_id=an", headers=self.key).json()

    def answer(self, run_id: str, request_id: str, action: str, content: Any = None, user: str = "an"):
        path = f"/v1/runs/{run_id}/inputs/{request_id}?external_user_id={user}"
        body = {"action": action, **({"content": content} if content is not None else {})}
        return self.client.post(path, json=body, headers=self.key)

    def work(self) -> None:
        while self.resumes.queued:
            assert self.services.chat_runs.resume(self.resumes.queued.pop(0))

    def history(self, conversation_id: str) -> list[dict]:
        path = f"/v1/conversations/{conversation_id}/messages?external_user_id=an"
        return self.client.get(path, headers=self.key).json()["messages"]

    def actions(self, run_id: str) -> list[str]:
        events = self.client.get("/console/api/audit-events", params={"run_id": run_id}).json()
        return [event["action"] for event in reversed(events)]

    def at(self, later: timedelta) -> None:
        clock = self.services.approvals.clock
        approvals = replace(self.services.approvals, clock=lambda: clock() + later)
        worker = replace(self.services.chat_runs, pauses=approvals)
        self.client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
            self.services, approvals=approvals, chat_runs=worker
        )


def test_the_model_asks_to_choose_and_continues_with_the_answer(client: TestClient) -> None:
    """Items 1, 3, 11, and 12."""
    world = World(client)

    waiting = world.ask()
    assert (waiting["status"], waiting["answer"]) == ("waiting", "Let me ask. ")
    [asked] = waiting["input_required"]
    assert (asked["kind"], asked["message"], asked["approver"], asked["arguments"]) == (
        "choose",
        "Which team?",
        "end_user",
        None,
    )
    assert asked["options"] == TEAMS["options"]
    assert world.run(waiting["run_id"])["input_required"] == [asked]

    answered = world.answer(waiting["run_id"], asked["request_id"], "accept", {"choice": ["hr"]})
    assert answered.json()["status"] == "answered"
    assert world.resumes.queued == [UUID(waiting["run_id"])]
    world.work()

    done = world.run(waiting["run_id"])
    assert (done["status"], done["answer"]) == ("succeeded", "Let me ask. Done.")
    assert '{"action": "accept", "content": {"choice": ["hr"]}}' in world.told[0]
    [message] = world.history(waiting["conversation_id"])
    [question] = message["questions"]
    assert (question["kind"], question["action"], question["content"]) == ("choose", "accept", {"choice": ["hr"]})
    assert world.actions(waiting["run_id"]) == [
        "input.requested",
        "input.answered",
        "tool_call.allowed",
        "tool_call.succeeded",
    ]


def test_the_next_message_still_carries_the_tool_result(client: TestClient) -> None:
    """Spec P4-15: the model reads what a tool returned in an earlier turn, without calling it again."""
    world = World(client)
    first = world.ask()
    [asked] = first["input_required"]
    world.answer(first["run_id"], asked["request_id"], "accept", {"choice": ["hr"]})
    world.work()

    body = {"query": "Which one did I pick?", "external_user_id": "an", "conversation_id": first["conversation_id"]}
    second = world.client.post("/v1/chat/messages", json=body, headers=world.key).json()

    assert (second["status"], second["answer"]) == ("succeeded", "Done.")
    assert len(world.told) == 2
    assert '"choice": ["hr"]' in world.told[1]


def test_a_declined_question_reaches_the_model(client: TestClient) -> None:
    """Item 4."""
    world = World(client)
    waiting = world.ask()

    response = world.answer(waiting["run_id"], waiting["input_required"][0]["request_id"], "decline")
    world.work()

    assert response.json()["status"] == "declined"
    assert '{"action": "decline"}' in world.told[0]
    assert world.run(waiting["run_id"])["status"] == "succeeded"


def test_a_question_nobody_answers_is_cancelled_by_timeout(client: TestClient) -> None:
    """Item 7."""
    world = World(client)
    waiting = world.ask()

    world.at(timedelta(minutes=31))
    world.services.approvals.expire_due()
    world.work()

    assert '"reason": "timeout"' in world.told[0]
    assert "input.expired" in world.actions(waiting["run_id"])
    late = world.answer(waiting["run_id"], waiting["input_required"][0]["request_id"], "accept", {"choice": ["hr"]})
    assert (late.status_code, late.json()["expired"]) == (409, True)


def test_an_answer_that_does_not_fit_is_refused_and_the_question_stays_open(client: TestClient) -> None:
    """Item 10, and the first answer wins (item 3)."""
    world = World(client)
    waiting = world.ask()
    run_id, request_id = waiting["run_id"], waiting["input_required"][0]["request_id"]

    wrong = world.answer(run_id, request_id, "accept", {"choice": ["finance"]})
    assert wrong.status_code == 422
    assert {k: wrong.json()[k] for k in ("code", "field")} == {"code": "invalid_input", "field": "choice"}
    assert "finance" not in wrong.text
    assert world.run(run_id)["status"] == "waiting"
    assert world.answer(run_id, request_id, "decline", {"choice": ["hr"]}).status_code == 422

    assert world.answer(run_id, request_id, "accept", {"choice": ["sales"]}).status_code == 200
    again = world.answer(run_id, request_id, "accept", {"choice": ["hr"]})
    assert (again.status_code, again.json()["status"]) == (409, "answered")


def test_someone_else_cannot_answer(client: TestClient) -> None:
    world = World(client)
    waiting = world.ask()

    other = world.answer(waiting["run_id"], waiting["input_required"][0]["request_id"], "decline", user="bo")

    assert other.status_code == 404


def test_a_secret_reaches_only_its_handler(client: TestClient, migrated_engine: Engine) -> None:
    """Item 5 and the step's check: the value is never in the model's messages, the stored run, or the logs."""
    world = World(client, tool="add_key", arguments={})
    waiting = world.ask()
    [asked] = waiting["input_required"]
    run_id, request_id = waiting["run_id"], asked["request_id"]
    assert asked["form"]["properties"]["api_key"] == {"type": "string", "format": "secret", "title": "API key"}

    refused = world.answer(run_id, request_id, "accept", {"provider": "openai", "api_key": "bad"})
    assert (refused.status_code, refused.json()["field"], refused.json()["rule"]) == (
        422,
        "api_key",
        "invalid_credential",
    )
    malformed = client.post(
        f"/v1/runs/{run_id}/inputs/{request_id}?external_user_id=an",
        content=f'{{"action": "maybe", "content": {{"api_key": "{SECRET}"}}}}',
        headers={**world.key, "content-type": "application/json"},
    )
    assert malformed.status_code == 422
    assert SECRET not in malformed.text

    answered = world.answer(run_id, request_id, "accept", {"provider": "openai", "api_key": SECRET})
    assert answered.status_code == 200
    world.work()

    assert world.handler.stored == [SECRET]
    [call] = world.key_tool.made
    assert call.answer is not None
    assert call.answer.content == {"provider": "openai", "api_key": "provided"}
    assert SECRET not in "".join(world.told)
    done = world.run(run_id)
    assert done["status"] == "succeeded"
    path = f"/v1/runs/{run_id}/events?external_user_id=an"
    first = client.get(path, headers=world.key).text
    paused_at = [event_id for event_id, event, _ in sse(first) if event == "input_required"][0] or ""
    events = first + client.get(path, headers={**world.key, "Last-Event-ID": paused_at}).text
    history = world.history(waiting["conversation_id"])
    assert history[0]["questions"][0]["content"] == {"provider": "openai", "api_key": "provided"}
    with migrated_engine.connect() as connection:
        stored = [
            connection.execute(text(f"SELECT coalesce(json_agg(t)::text, '') FROM {table} t")).scalar_one()
            for table in ("input_requests", "messages", "audit_events", "run_states", "tool_executions")
        ]
    for seen in (*stored, events, json.dumps(done), json.dumps(history)):
        assert SECRET not in seen
    assert "provided" in stored[0]
    assert [e for _, e, _ in sse(events) if e != "ping"][-1] == "message_end"


def visitor_asks(client: TestClient, world: World) -> tuple[dict[str, str], dict]:
    """A visitor who did not sign in chats through the widget; returns their token and what the run asks."""
    token = widget_token(client, world.app)
    stream = client.post("/widget/api/chat", json={"query": "Help me."}, headers=token).text
    [asked] = [data for _, event, data in sse(stream) if event == "input_required"]
    return token, asked


def test_a_visitor_who_did_not_sign_in_may_answer_a_question(client: TestClient) -> None:
    """Settled with the owner: anonymous visitors answer questions without secret fields."""
    world = World(client)
    token, asked = visitor_asks(client, world)
    [request] = asked["requests"]

    path = f"/widget/api/runs/{asked['run_id']}/inputs/{request['request_id']}"
    response = client.post(path, json={"action": "accept", "content": {"choice": ["sales"]}}, headers=token)

    assert response.json()["status"] == "answered"


def test_a_visitor_who_did_not_sign_in_cannot_send_a_secret(client: TestClient) -> None:
    world = World(client, tool="add_key", arguments={})
    token, asked = visitor_asks(client, world)
    [request] = asked["requests"]

    path = f"/widget/api/runs/{asked['run_id']}/inputs/{request['request_id']}"
    body = {"action": "accept", "content": {"provider": "openai", "api_key": SECRET}}
    response = client.post(path, json=body, headers=token)

    assert (response.status_code, response.json()["code"]) == (403, "not_approver")
    assert world.handler.stored == []
