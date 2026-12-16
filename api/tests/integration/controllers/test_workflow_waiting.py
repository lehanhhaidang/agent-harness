"""Workflows that wait for agents and people (spec P4-05, items 5, 9, and 12): real PostgreSQL and Redis, scripted
models, and inline workers for chat runs and workflow runs."""

from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient

from adapters.agent_runtime.pydantic_ai_runner import PydanticAIChatRunner
from extensions.application_services import ApplicationServices
from libs.clock import utcnow
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.workflows.agents import WorkflowAgentService
from services.workflows.run_contracts import WorkflowRunId
from services.workflows.runs import WorkflowRunService
from tests.fakes.chat import scripted_model
from tests.integration.controllers.test_console_auth import run_setup, sign_in
from tests.integration.controllers.test_widget_chat import InlineQueue

BASE = "/console/api/workflows"
REQUESTS = "/console/api/workflow-requests"
MODEL = {"provider": "openai", "model": "gpt-test"}


@dataclass
class InlineRuns:
    """Runs queued workflow runs in the test process, after the one being moved lets go of it."""

    worker: WorkflowRunService | None = None
    pending: list[WorkflowRunId] = field(default_factory=list)
    draining: bool = False

    def enqueue(self, run_id: WorkflowRunId) -> None:
        self.pending.append(run_id)
        if self.draining:
            return
        self.draining = True
        try:
            while self.pending:
                assert self.worker is not None
                self.worker.advance(self.pending.pop(0))
        finally:
            self.draining = False


def setup(client: TestClient, answer: str = "Agent says hi") -> dict[str, str]:
    run_setup(client)
    csrf = {"X-CSRF-Token": sign_in(client)}
    client.put("/console/api/providers/openai/credentials", json={"values": {"api_key": "sk-test-0"}}, headers=csrf)
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    chat = replace(
        services.chat_runs, model=PydanticAIChatRunner(scripted_model([answer]), GuardedOutboundHttp(OutboundPolicy()))
    )
    queue = InlineRuns()
    current = services.workflow_runs.steps.agents
    assert isinstance(current, WorkflowAgentService)
    agents = replace(current, queue=InlineQueue(chat))
    steps = replace(services.workflow_runs.steps, agents=agents)
    worker = replace(services.workflow_runs, queue=queue, steps=steps, sleep=lambda _: None)
    queue.worker = worker
    chat.runs._ended.target = worker.continue_after  # pyrefly: ignore[missing-attribute]
    requests = replace(services.workflow_requests, continue_after=worker.continue_after)
    client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
        services, workflow_runs=worker, workflow_requests=requests, chat_runs=chat
    )
    return csrf


def node(key: str, node_type: str, **settings: Any) -> dict:
    return {"key": key, "type": node_type, "title": key, "position": {"x": 0, "y": 0}, "settings": settings}


def edge(source: str, target: str, handle: str = "out") -> dict:
    return {"source": source, "handle": handle, "target": target}


def run_of(client: TestClient, csrf: dict[str, str], nodes: list[dict], edges: list[dict]) -> str:
    created = client.post(BASE, json={"name": f"wf-{uuid4().hex[:8]}"}, headers=csrf).json()
    saved = client.put(f"{BASE}/{created['id']}/draft", json={"graph": {"nodes": nodes, "edges": edges}}, headers=csrf)
    assert saved.json()["problems"] == [], saved.json()
    started = client.post(f"{BASE}/{created['id']}/runs", json={"test": True}, headers=csrf)
    assert started.status_code == 202, started.text
    return started.json()["run_id"]


def result(client: TestClient, run_id: str) -> dict:
    return client.get(f"{BASE}/runs/{run_id}").json()


def by_key(found: dict) -> dict[str, dict]:
    return {n["key"]: n for n in found["nodes"]}


APPROVAL = (
    [
        node("start", "start"),
        node("check", "ask", kind="approval", message="Post at {{start.time}}?"),
        node("yes", "template", text="posted"),
        node("no", "template", text="dropped"),
        node("end", "end", outputs=[{"name": "said", "value": "done"}]),
    ],
    [
        edge("start", "check"),
        edge("check", "yes", "approved"),
        edge("check", "no", "rejected"),
        edge("yes", "end"),
        edge("no", "end"),
    ],
)


def test_a_run_waits_for_an_approval_and_follows_the_decision(client: TestClient) -> None:
    csrf = setup(client)
    approved = run_of(client, csrf, *APPROVAL)
    assert result(client, approved)["status"] == "waiting"
    asked = client.get(REQUESTS).json()
    assert [(r["kind"], r["node_key"], r["run_id"]) for r in asked] == [("approval", "check", approved)]

    assert client.post(f"{REQUESTS}/{asked[0]['id']}", json={"action": "accept"}, headers=csrf).status_code == 204
    done = result(client, approved)
    assert done["status"] == "succeeded", done
    assert (by_key(done)["yes"]["status"], by_key(done)["no"]["status"]) == ("succeeded", "skipped")
    assert by_key(done)["check"]["outputs"]["decision"] == "approved"
    again = client.post(f"{REQUESTS}/{asked[0]['id']}", json={"action": "decline"}, headers=csrf)
    assert (again.status_code, again.json()["code"]) == (409, "already_decided")

    rejected = run_of(client, csrf, *APPROVAL)
    request_id = client.get(REQUESTS).json()[0]["id"]
    client.post(f"{REQUESTS}/{request_id}", json={"action": "decline"}, headers=csrf)
    assert by_key(result(client, rejected))["no"]["status"] == "succeeded"


def test_a_request_nobody_answers_in_time_follows_rejected(client: TestClient) -> None:
    csrf = setup(client)
    run_id = run_of(client, csrf, *APPROVAL)
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    later = replace(services.workflow_requests, clock=lambda: utcnow() + timedelta(days=2))
    assert later.expire_due() == 1
    assert by_key(result(client, run_id))["no"]["status"] == "succeeded"
    assert client.get(REQUESTS).json() == []


def test_an_agent_node_runs_an_existing_agent_and_waits_for_its_answer(client: TestClient) -> None:
    csrf = setup(client, "Agent says hi")
    agent = client.post("/console/api/apps", json={"name": "Editor", "model": MODEL}, headers=csrf).json()
    role = client.post(f"/console/api/apps/{agent['id']}/roles", json={"name": "staff"}, headers=csrf).json()
    prompt = f"/console/api/apps/roles/{role['id']}/prompt"
    client.put(f"{prompt}/draft", json={"content": "You edit news."}, headers=csrf)
    client.post(f"{prompt}/publish", headers=csrf)
    nodes = [
        node("start", "start"),
        node("edit", "agent", mode="use", agent_id=agent["id"], role_id=role["id"], message="Edit this"),
        node("end", "end", outputs=[{"name": "answer", "value": "{{edit.answer}}"}]),
    ]
    run_id = run_of(client, csrf, nodes, [edge("start", "edit"), edge("edit", "end")])

    done = result(client, run_id)
    assert done["status"] == "succeeded", done
    assert done["outputs"] == {"answer": "Agent says hi"}
    kinds = [d["kind"] for d in client.get(f"/console/api/apps/{agent['id']}/deployments").json()]
    assert "workflow" not in kinds


def test_a_for_each_runs_an_agent_defined_in_the_node_for_each_item(client: TestClient) -> None:
    csrf = setup(client, "Short summary")
    step = {
        "type": "agent",
        "settings": {"mode": "define", "model": MODEL, "instructions": "Summarize.", "message": "{{item}}"},
    }
    nodes = [
        node("start", "start"),
        node("list", "template", text="first\nsecond"),
        node("each", "for_each", list="{{list.text}}", step=step),
        node("end", "end", outputs=[{"name": "results", "value": "{{each.results}}"}]),
    ]
    run_id = run_of(client, csrf, nodes, [edge("start", "list"), edge("list", "each"), edge("each", "end")])

    done = result(client, run_id)
    assert done["status"] == "succeeded", done
    assert done["outputs"] == {"results": ["Short summary", "Short summary"]}
    assert [a["name"] for a in client.get("/console/api/apps").json()] == []
