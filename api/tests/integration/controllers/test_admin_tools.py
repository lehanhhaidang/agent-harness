"""Admin tools end to end (spec P4-02): real PostgreSQL and Redis, a scripted model.

Changes that wait for a confirmation are chatted through the console, whose assistant is the Setup Agent since
P4-03 (it has every admin tool). Runs that never wait use an ordinary app with admin tools in its playground,
where drafts are tried and nothing pauses (spec UI-02). Admin UI requests cannot attach admin tools (spec AC-00,
item 17a), so the tests attach them through the store, as the platform does for the Setup Agent. Queued resumes
are held back until a test runs them.
"""

import json
from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from sqlalchemy import Engine, text

from adapters.agent_runtime.pydantic_ai_runner import PydanticAIChatRunner
from domain.tools.policy import CallPolicy
from enums.tool_policy import ToolMode
from enums.tools import ToolSource
from extensions.application_services import ApplicationServices
from libs.caller import AppId, WorkspaceId
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.tool_policy.contracts import AttachedTool, AttachmentId
from tests.integration.controllers.test_approvals import HeldResumes
from tests.integration.controllers.test_v1_api import sign_in
from tests.integration.controllers.test_widget_chat import InlineQueue, ready_app, sse, widget_token

SECRET = "sk-or-TOP-SECRET-4242"


def result_of(told: str) -> Any:
    """The JSON a tool returned, from inside its `<tool_result>` block."""
    return json.loads(told.split(">\n", 1)[1].rsplit("\n</tool_result>", 1)[0])


class World:
    """The `Support` app turned into an admin assistant: widget off, the owner reaches it through the console."""

    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.app = ready_app(client)
        self.csrf = sign_in(client)
        self.workspace_id = WorkspaceId(UUID(client.get("/console/api/me").json()["workspace_id"]))
        deployments = client.get(f"/console/api/apps/{self.app['id']}/deployments").json()
        self.widget = next(d for d in deployments if d["kind"] == "widget")
        self.resumes = HeldResumes()
        self.told: list[str] = []
        self.call: tuple[str, dict[str, Any]] = ("workspace_overview", {})

    @property
    def services(self) -> ApplicationServices:
        return self.client.app.state.services  # pyrefly: ignore[missing-attribute]

    def set_widget(self, enabled: bool):
        path = f"/console/api/deployments/{self.widget['id']}"
        return self.client.patch(path, json={"enabled": enabled}, headers=self.csrf)

    def attach(self, tool: str, **settings: str) -> None:
        """Attach an admin tool to the `Support` app through the store, `allow`, with `settings`."""
        policies = self.services.tool_policies
        definition = next(d for d in policies.tools.definitions(self.workspace_id) if d.name == tool)
        attached = AttachedTool(
            id=AttachmentId(uuid4()),
            workspace_id=self.workspace_id,
            app_id=AppId(UUID(self.app["id"])),
            tool=tool,
            source=ToolSource.NATIVE,
            source_id=definition.plugin,
            fingerprint=definition.fingerprint,
            policy=CallPolicy(ToolMode.ALLOW),
        )
        context = f"app-tool-settings:{attached.workspace_id}:{attached.id}"
        encrypted = policies.cipher.encrypt(json.dumps(settings), context) if settings else None
        policies.store.create(replace(attached, encrypted_settings=encrypted), max_tools=50)

    def open_console(self, *tools: str, **settings: str) -> None:
        """Attach `tools` to the `Support` app (widget off); chats go to the Setup Agent unless `playground()`."""
        assert self.set_widget(False).status_code == 200
        for tool in tools:
            self.attach(tool, **settings)
        self._install()

    def playground(self) -> dict[str, str]:
        """A session on the `Support` app's playground, as the owner."""
        path = f"/console/api/apps/{self.app['id']}/playground/session"
        return {"Authorization": f"Bearer {self.client.post(path, headers=self.csrf).json()['token']}"}

    def _install(self) -> None:
        async def stream(messages: list[ModelMessage], _: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
            returns = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
            if not returns:
                name, args = self.call
                yield {0: DeltaToolCall(name, json_args=json.dumps(args), tool_call_id="c0")}
                return
            self.told.append(str(returns[-1].content))
            yield "Done."

        runner = PydanticAIChatRunner(
            lambda *_: FunctionModel(stream_function=stream), GuardedOutboundHttp(OutboundPolicy())
        )
        approvals = replace(self.services.approvals, queue=self.resumes)
        worker = replace(self.services.chat_runs, model=runner, pauses=approvals)
        chat = replace(self.services.chat, queue=InlineQueue(worker), pauses=approvals)
        self.client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
            self.services, chat=chat, chat_runs=worker, approvals=approvals
        )

    def chat(self, tool: str, args: dict[str, Any], token: dict[str, str] | None = None) -> dict:
        """The owner asks through the console; returns the `input_required` event, or the last event."""
        self.call = (tool, args)
        if token is None:
            session = self.client.post("/console/api/deployments/console/session", headers=self.csrf).json()
            token = {"Authorization": f"Bearer {session['token']}"}
        self.token = token
        frames = sse(self.client.post("/widget/api/chat", json={"query": "Set it up."}, headers=token).text)
        events = [(event, data) for _, event, data in frames if event != "ping"]
        waiting = [data for event, data in events if event == "input_required"]
        return waiting[0] if waiting else events[-1][1]

    def work(self) -> None:
        while self.resumes.queued:
            assert self.services.chat_runs.resume(self.resumes.queued.pop(0))

    def approve(self, asked: dict) -> None:
        [request] = asked["requests"]
        path = f"/widget/api/runs/{asked['run_id']}/approvals/{request['request_id']}"
        assert self.client.post(path, json={"decision": "approve"}, headers=self.token).status_code == 200
        self.work()

    def app_names(self) -> list[str]:
        return [app["name"] for app in self.client.get("/console/api/apps").json()]


def test_admin_tools_are_not_attached_through_the_admin_ui_and_keep_their_app_there(client: TestClient) -> None:
    """Item 6, and spec AC-00 item 17a."""
    world = World(client)
    path = f"/console/api/apps/{world.app['id']}/tools"

    refused = client.post(path, json={"tool": "create_app"}, headers=world.csrf)
    listed = [t["tool"] for t in client.get(f"{path}/available").json()]

    assert (refused.status_code, refused.json()["code"]) == (422, "tool_not_available")
    assert "create_app" not in listed
    assert world.set_widget(False).status_code == 200
    world.attach("create_app")
    reopened = world.set_widget(True)
    assert (reopened.status_code, reopened.json()["code"]) == (422, "admin_tools_attached")


def test_a_change_waits_for_the_admin_and_is_made_as_them(client: TestClient) -> None:
    """Items 1 and 2: the admin sees the exact arguments, confirms, and the Admin UI's use case runs."""
    world = World(client)
    world.open_console("create_app")
    args = {"name": "Shop bot", "provider": "openai", "model": "gpt-4o-mini"}

    asked = world.chat("create_app", args)

    [request] = asked["requests"]
    assert (request["approver"], request["arguments"]) == ("end_user", args)
    assert "Shop bot" not in world.app_names()
    world.approve(asked)
    assert "Shop bot" in world.app_names()
    assert result_of(world.told[0])["name"] == "Shop bot"


def test_reads_run_at_once_and_a_change_too_once_asking_is_off(client: TestClient) -> None:
    """Items 2 and the read group: nothing waits."""
    world = World(client)
    world.open_console("workspace_overview")
    world.attach("create_app", ask_before_changing="false")

    playground = world.playground()
    ended = world.chat("workspace_overview", {}, token=playground)
    assert ended["type"] == "message_end"
    overview = result_of(world.told[0])
    assert {"name": "openai", "label": "OpenAI", "key_saved": True} in overview["providers"]
    assert [a["this_assistant"] for a in overview["apps"] if a["name"] == "Support"] == [True]

    assert world.chat("create_app", {"name": "Quick bot"}, token=playground)["type"] == "message_end"
    assert "Quick bot" in world.app_names()


def test_a_sensitive_change_always_asks(client: TestClient) -> None:
    """Item 3: publishing reaches live users, so it asks even in `allow` mode."""
    world = World(client)
    world.open_console("publish_prompt")
    other = client.post("/console/api/apps", json={"name": "Other"}, headers=world.csrf).json()
    client.put(f"/console/api/apps/{other['id']}/prompt/draft", json={"content": "Be kind."}, headers=world.csrf)

    asked = world.chat("publish_prompt", {"app_id": other["id"]})

    assert asked["type"] == "input_required"
    world.approve(asked)
    assert result_of(world.told[0])["published_version"] == 1


def test_widget_tools_create_a_missing_widget_and_ask_which_of_several(client: TestClient) -> None:
    """Spec AC-02, items 10 to 12: agents start with no widget."""
    world = World(client)
    world.open_console("embed_snippet", "set_widget_access")
    other = client.post("/console/api/apps", json={"name": "Other"}, headers=world.csrf).json()
    deployments = f"/console/api/apps/{other['id']}/deployments"

    world.chat("embed_snippet", {"app_id": other["id"]}, token=world.playground())
    assert result_of(world.told[-1])["widget"] is None

    access = {"app_id": other["id"], "allowed_origins": ["https://shop.example.com"], "anonymous_access": True}
    world.approve(world.chat("set_widget_access", access))
    created = result_of(world.told[-1])
    [widget] = client.get(deployments).json()
    assert (created["created"], widget["enabled"], widget["anonymous_enabled"]) == (True, True, True)
    assert widget["allowed_origins"] == ["https://shop.example.com"]

    second = client.post(deployments, json={"kind": "widget", "name": "Docs site"}, headers=world.csrf).json()
    world.approve(world.chat("set_widget_access", {"app_id": other["id"], "enabled": False}))
    assert "several widgets" in world.told[-1]
    assert {d["id"]: d["enabled"] for d in client.get(deployments).json()} == {widget["id"]: True, second["id"]: False}

    named = {"app_id": other["id"], "deployment_id": second["id"], "enabled": True}
    world.approve(world.chat("set_widget_access", named))
    assert result_of(world.told[-1])["created"] is False
    assert {d["id"]: d["enabled"] for d in client.get(deployments).json()} == {widget["id"]: True, second["id"]: True}


def test_the_assistant_cannot_change_its_own_app(client: TestClient) -> None:
    """Item 9."""
    world = World(client)
    world.open_console("update_app", ask_before_changing="false")

    world.chat("update_app", {"app_id": world.app["id"], "name": "Hijacked"}, token=world.playground())

    assert "admin_tool_own_app" in world.told[0]
    assert "Hijacked" not in world.app_names()


def test_a_provider_key_goes_through_the_secret_form(client: TestClient, migrated_engine: Engine) -> None:
    """The `save_provider_key` form: the key reaches the provider settings and nothing else."""
    world = World(client)
    world.open_console("save_provider_key")

    asked = world.chat("save_provider_key", {"provider": "openrouter"})

    [request] = asked["requests"]
    fields = request["form"]["properties"]
    assert (request["kind"], fields["provider"]["default"]) == ("form", "openrouter")
    assert fields["api_key"] == {"type": "string", "format": "secret", "title": "API key"}
    path = f"/widget/api/runs/{asked['run_id']}/inputs/{request['request_id']}"
    body = {"action": "accept", "content": {"provider": "openrouter", "api_key": SECRET}}
    assert client.post(path, json=body, headers=world.token).status_code == 200
    world.work()

    assert result_of(world.told[0]) == {"saved": True, "provider": "openrouter"}
    providers = {p["name"]: p for p in client.get("/console/api/providers").json()}
    assert providers["openrouter"]["configured"] is True
    with migrated_engine.connect() as connection:
        for table in ("input_requests", "messages", "audit_events", "run_states", "tool_executions"):
            dump = connection.execute(text(f"SELECT coalesce(json_agg(t)::text, '') FROM {table} t")).scalar_one()
            assert SECRET not in dump


def test_a_run_from_another_channel_never_gets_admin_tools(client: TestClient, migrated_engine: Engine) -> None:
    """Item 7: even when the widget was turned on behind the harness's back."""
    world = World(client)
    world.open_console("create_app")
    with migrated_engine.begin() as connection:
        connection.execute(text("UPDATE deployments SET enabled = true WHERE id = :id"), {"id": world.widget["id"]})

    ended = world.chat("create_app", {"name": "Sneaky bot"}, token=widget_token(client, world.app))

    assert ended["type"] == "message_end"
    assert "Sneaky bot" not in world.app_names()
