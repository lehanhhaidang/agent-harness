"""An agent calls a workflow as a tool (spec W10-02): real PostgreSQL and Redis, a scripted model.

The chat runs inline; a workflow run it starts stays queued until a test moves it, as a worker would.
"""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from typing import Any
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from adapters.agent_runtime.pydantic_ai_runner import PydanticAIChatRunner
from enums.deployments import DeploymentKind
from enums.tools import ToolErrorCode
from extensions.application_services import ApplicationServices
from libs.caller import AppId, WorkspaceId
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.chat.contracts import RunId, ToolCall
from services.retrieval.contracts import Requester
from services.tool_policy.run import RunToolsetService
from services.tools.contracts import ToolContext
from services.workflows.agents import WorkflowAgentService
from services.workflows.run_contracts import WorkflowRunId
from tests.integration.controllers.test_v1_api import api_deployment, bearer, create_key, sign_in
from tests.integration.controllers.test_widget_chat import InlineQueue, ready_app
from tests.integration.controllers.test_workflow_runs import InlineRuns, edge, node

WORKFLOWS = "/console/api/workflows"
TOOLS = "/console/api/workflow-tools"
TOOL = "workflow__refund"
INPUTS = {
    "type": "object",
    "properties": {"order_id": {"type": "string", "title": "Order"}},
    "required": ["order_id"],
}


@dataclass
class World:
    """The Support agent with the workflow "Refund" as an allowed tool, chatted with through a `/v1` key."""

    client: TestClient

    def __post_init__(self) -> None:
        self.app = ready_app(self.client)
        self.csrf = sign_in(self.client)
        self.arguments: dict[str, Any] = {"order_id": "A-7"}
        self.offered: list[dict[str, Any]] = []
        self.told: list[str] = []
        self.seen: list[ModelMessage] = []
        self.workflow = self.publish(
            [node("start", "start", inputs=INPUTS), node("note", "template", text=NOTE), node("end", "end")],
            [edge("start", "note"), edge("note", "end")],
        )
        self.tool = self.offer(self.workflow)
        self.attached = f"/console/api/apps/{self.app['id']}/tools"
        self.post(self.attached, {"tool": TOOL, "policy": {"mode": "allow"}})
        deployment = api_deployment(self.client, self.app, self.csrf)
        key = create_key(self.client, deployment, self.csrf, name="Bot", identity_mode="server_key")
        self.key = bearer(key)
        self._install()

    @property
    def services(self) -> ApplicationServices:
        return self.client.app.state.services  # pyrefly: ignore[missing-attribute]

    def _install(self) -> None:
        async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
            returns = [str(p.content) for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
            self.seen = messages
            self.offered = [{"name": t.name, "schema": t.parameters_json_schema} for t in info.function_tools]
            if returns or not self.offered:
                self.told = returns
                yield "Done."
                return
            yield {0: DeltaToolCall(TOOL, json_args=json.dumps(self.arguments), tool_call_id="c1")}

        runner = PydanticAIChatRunner(
            lambda *_: FunctionModel(stream_function=stream), GuardedOutboundHttp(OutboundPolicy())
        )
        worker = replace(self.services.chat_runs, model=runner)
        chat = replace(self.services.chat, queue=InlineQueue(worker))
        self.client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
            self.services, chat=chat, chat_runs=worker
        )

    def post(self, path: str, body: dict, expected: int = 201) -> dict:
        response = self.client.post(path, json=body, headers=self.csrf)
        assert response.status_code == expected, response.text
        return response.json()

    def publish(self, nodes: list[dict], edges: list[dict], workflow_id: str | None = None) -> str:
        """Save, publish, and turn on; a new workflow unless one is given."""
        if workflow_id is None:
            workflow_id = self.post(WORKFLOWS, {"name": f"wf-{uuid4().hex[:8]}"})["id"]
        url = f"{WORKFLOWS}/{workflow_id}"
        graph = {"version": 1, "nodes": nodes, "edges": edges}
        saved = self.client.put(f"{url}/draft", json={"graph": graph}, headers=self.csrf).json()
        assert saved["problems"] == [], saved
        published = self.client.post(f"{url}/publish", headers=self.csrf)
        assert published.status_code in (200, 201), published.text
        self.turn(workflow_id, on=True)
        return workflow_id

    def turn(self, workflow_id: str, *, on: bool) -> None:
        done = self.client.put(f"{WORKFLOWS}/{workflow_id}/enabled", json={"enabled": on}, headers=self.csrf)
        assert done.status_code == 200, done.text

    def offer(self, workflow_id: str) -> dict:
        return self.post(TOOLS, {"workflow_id": workflow_id, "name": "Refund", "description": "Refund an order."})

    def ask(self, user: str = "an") -> dict:
        response = self.client.post(
            "/v1/chat/messages", json={"query": "Refund A-7", "external_user_id": user}, headers=self.key
        )
        assert response.status_code == 200, response.text
        return response.json()

    def runs(self, workflow_id: str | None = None) -> list[dict]:
        return self.client.get(f"{WORKFLOWS}/{workflow_id or self.workflow}/runs").json()

    def finished(self, run_id: str) -> dict:
        self.services.workflow_runs.advance(WorkflowRunId(UUID(run_id)))
        return self.client.get(f"{WORKFLOWS}/runs/{run_id}").json()

    def attachment(self) -> dict:
        return next(t for t in self.client.get(self.attached).json()["tools"] if t["tool"] == TOOL)


NOTE = "{{start.inputs.order_id}} for {{start.caller.user_id}}"


@pytest.fixture
def world(client: TestClient) -> World:
    return World(client)


def test_an_agent_starts_the_workflow_and_the_run_names_the_chat(world: World) -> None:
    answer = world.ask()

    [run] = world.runs()
    assert '"status": "started"' in world.told[0]
    assert run["id"] in world.told[0]
    assert (run["trigger"], run["status"]) == ("agent", "queued")
    done = world.finished(run["id"])
    assert done["status"] == "succeeded", done
    assert next(n for n in done["nodes"] if n["key"] == "note")["outputs"]["text"] == "A-7 for an"
    assert done["start"]["caller"]["agent_id"] == world.app["id"]
    assert done["called_by"] == {
        "agent_id": world.app["id"],
        "agent_name": "Support",
        "chat_agent_id": world.app["id"],
        "conversation_id": answer["conversation_id"],
    }


def test_wrong_arguments_start_nothing(world: World) -> None:
    world.arguments = {}
    world.ask()
    assert "order_id" in world.told[0]
    assert world.runs() == []


def test_a_workflow_that_is_off_is_not_offered(world: World) -> None:
    world.turn(world.workflow, on=False)
    world.ask()
    assert world.offered == []
    assert world.attachment()["unavailable"] == "workflow_off"
    world.turn(world.workflow, on=True)
    world.ask()
    assert [t["name"] for t in world.offered] == [TOOL]


def test_the_next_turn_offers_the_published_inputs(world: World) -> None:
    assert not world.attachment()["changed"]
    inputs = {**INPUTS, "properties": {**INPUTS["properties"], "reason": {"type": "string"}}}
    world.publish([node("start", "start", inputs=inputs), node("end", "end")], [edge("start", "end")], world.workflow)
    world.ask()
    assert set(world.offered[0]["schema"]["properties"]) == {"order_id", "reason"}
    assert world.attachment()["changed"]


def test_the_same_call_again_finds_its_run(world: World) -> None:
    chat_run = world.ask()["run_id"]
    record = world.services.chat_runs.runs.load(RunId(UUID(chat_run)))
    assert record is not None
    owner = record.owner
    tool = world.services.workflow_tools.run_tool(
        TOOL, ToolContext(WorkspaceId(owner.workspace_id), AppId(owner.app_id), Requester(), record.run_id)
    )
    assert tool is not None
    assert tool.repeatable
    call = ToolCall("c2", {"order_id": "B-1"}, idempotency_key=f"{chat_run}:c2")
    first, again = tool.invoke(call), tool.invoke(call)
    assert first.text == again.text
    assert len(world.runs()) == 2
    invalid = tool.invoke(replace(call, call_id="c3", idempotency_key="x", arguments={"order_id": 5}))
    assert invalid.error_code == ToolErrorCode.INVALID_ARGUMENTS
    world.turn(world.workflow, on=False)
    off = tool.invoke(replace(call, call_id="c4", idempotency_key="y"))
    assert off.error_code == ToolErrorCode.WORKFLOW_UNAVAILABLE


def test_an_agent_inside_the_workflow_cannot_start_it_again(world: World) -> None:
    current = world.services.workflow_runs.steps.agents
    assert isinstance(current, WorkflowAgentService)
    queue = InlineRuns()
    steps = replace(
        world.services.workflow_runs.steps, agents=replace(current, queue=InlineQueue(world.services.chat_runs))
    )
    worker = replace(world.services.workflow_runs, queue=queue, steps=steps)
    queue.worker = worker
    agent = node("agent", "agent", mode="use", agent_id=world.app["id"], message="go")
    nodes = [node("start", "start", inputs=INPUTS), agent, node("end", "end")]
    world.publish(nodes, [edge("start", "agent"), edge("agent", "end")], world.workflow)

    world.ask()
    [run] = world.runs()
    assert '"status": "started"' in world.told[0]
    worker.advance(WorkflowRunId(UUID(run["id"])))

    assert "already running" in world.told[0]
    assert len(world.runs()) == 1


def test_a_workflow_in_use_is_not_deleted(world: World) -> None:
    url = f"{WORKFLOWS}/{world.workflow}"
    call = node("sub", "execute_workflow", workflow_id=world.workflow, version=1, inputs={"order_id": "A"})
    other = world.publish(
        [node("start", "start"), call, node("end", "end")], [edge("start", "sub"), edge("sub", "end")]
    )
    refused = world.client.delete(url, headers=world.csrf)
    assert (refused.status_code, refused.json()["code"]) == (409, "workflow_in_use")
    used_by = [(u["kind"], u["id"]) for u in refused.json()["used_by"]]
    assert used_by == [("agent", world.app["id"]), ("workflow", other)]
    assert world.client.get(f"{url}/uses").json() == refused.json()["used_by"]

    assert world.client.delete(f"{WORKFLOWS}/{other}", headers=world.csrf).status_code == 204
    assert world.client.delete(f"{world.attached}/{TOOL}", headers=world.csrf).status_code == 204
    assert world.client.delete(url, headers=world.csrf).status_code == 204
    assert world.client.get(TOOLS).json() == []


def test_a_tool_keeps_its_name_and_a_workflow_has_one(world: World) -> None:
    path = f"{TOOLS}/{world.tool['id']}"
    renamed = world.client.put(path, json={"name": "Money back", "description": "New."}, headers=world.csrf).json()
    assert (renamed["tool_name"], renamed["name"], renamed["ready"]) == (TOOL, "Money back", True)
    again = {"workflow_id": world.workflow, "name": "Other", "description": "Again."}
    assert world.post(TOOLS, again, expected=409)["code"] == "workflow_already_tool"
    assert world.post(TOOLS, {**again, "workflow_id": str(uuid4())}, expected=422)["code"] == "workflow_tool_invalid"
    assert world.client.delete(path, headers=world.csrf).status_code == 204
    assert world.client.get(world.attached).json()["tools"] == []


def test_it_is_not_tried_outside_a_chat(world: World) -> None:
    tried = world.client.post(f"/console/api/tools/{TOOL}/try", json={"arguments": {}}, headers=world.csrf)
    assert tried.status_code in (409, 422), tried.text
    assert world.runs() == []


def test_a_chain_that_is_too_long_or_a_full_queue_starts_nothing(world: World) -> None:
    chat_run = world.ask()["run_id"]
    record = world.services.chat_runs.runs.load(RunId(UUID(chat_run)))
    assert record is not None
    context = ToolContext(
        WorkspaceId(record.owner.workspace_id), AppId(record.owner.app_id), Requester(), record.run_id
    )
    call = ToolCall("c2", {"order_id": "B-1"}, idempotency_key=f"{chat_run}:c2")

    shallow = replace(world.services.workflow_tools, max_depth=0).run_tool(TOOL, context)
    assert shallow is not None
    assert shallow.invoke(call).error_code == ToolErrorCode.WORKFLOW_TOOL_DEPTH_EXCEEDED

    runs = world.services.workflow_runs
    full = replace(runs, steps=replace(runs.steps, limits=replace(runs.steps.limits, max_queued=1)))
    busy = replace(world.services.workflow_tools, workflows=full).run_tool(TOOL, context)
    assert busy is not None
    assert busy.invoke(call).error_code == ToolErrorCode.WORKFLOW_BUSY
    assert len(world.runs()) == 1


def test_scoring_an_agent_starts_nothing(world: World) -> None:
    toolsets = world.services.chat_runs.toolsets
    assert isinstance(toolsets, RunToolsetService)
    channels = Mock(deployment_kind=Mock(return_value=DeploymentKind.EVALUATION))
    worker = replace(world.services.chat_runs, toolsets=replace(toolsets, channels=channels))
    chat = replace(world.services.chat, queue=InlineQueue(worker))
    world.client.app.state.services = replace(world.services, chat=chat)  # pyrefly: ignore[missing-attribute]
    world.ask()
    assert world.offered == []
    assert world.runs() == []


def test_a_sub_workflow_knows_who_called(world: World) -> None:
    child = world.publish(
        [node("start", "start"), node("note", "template", text="{{start.caller.user_id}}"), node("end", "end")],
        [edge("start", "note"), edge("note", "end")],
    )
    call = node("sub", "execute_workflow", workflow_id=child, version=1, inputs={})
    world.publish(
        [node("start", "start", inputs=INPUTS), call, node("end", "end")],
        [edge("start", "sub"), edge("sub", "end")],
        world.workflow,
    )
    queue = InlineRuns()
    worker = replace(world.services.workflow_runs, queue=queue)
    queue.worker = worker

    world.ask()
    [run] = world.runs()
    worker.advance(WorkflowRunId(UUID(run["id"])))
    [sub] = world.runs(child)

    done = world.client.get(f"{WORKFLOWS}/runs/{sub['id']}").json()
    assert next(n for n in done["nodes"] if n["key"] == "note")["outputs"]["text"] == "an"
    assert done["called_by"] is None
