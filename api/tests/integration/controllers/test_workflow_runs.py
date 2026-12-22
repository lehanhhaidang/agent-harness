"""Running workflows (spec P4-05, items 4-15): real PostgreSQL and Redis, a scripted model, inline workers."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient

from adapters.workflows.steps import ChatWorkflowModels
from extensions.application_services import ApplicationServices
from services.chat.contracts import ModelRequest, ModelResult, TextChunk
from services.chat.events import Usage
from services.workflows.run_contracts import NodeResult, WorkflowRunId
from services.workflows.runs import WorkflowRunService
from tests.integration.controllers.test_console_auth import run_setup, sign_in

BASE = "/console/api/workflows"
MODEL = {"provider": "openai", "model": "gpt-test"}


@dataclass
class Answers:
    """A model runner that answers each request with the next answer, then repeats the last one."""

    answers: list[str]
    requests: list[ModelRequest] = field(default_factory=list)

    def run(self, request: ModelRequest, sink: Callable[[Any], bool]) -> ModelResult:
        self.requests.append(request)
        sink(TextChunk(text=self.answers[min(len(self.requests), len(self.answers)) - 1]))
        return ModelResult(usage=Usage(input_tokens=7, output_tokens=2), completed=True)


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


def setup(client: TestClient, answers: list[str]) -> tuple[dict[str, str], Answers]:
    run_setup(client)
    csrf = {"X-CSRF-Token": sign_in(client)}
    client.put("/console/api/providers/openai/credentials", json={"values": {"api_key": "sk-test-0"}}, headers=csrf)
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    runner, queue = Answers(answers), InlineRuns()
    current = services.workflow_runs.steps
    limits = replace(current.limits, retry_seconds=0)
    steps = replace(current, models=ChatWorkflowModels(runner, services.chat_runs.credentials), limits=limits)
    worker = replace(services.workflow_runs, queue=queue, steps=steps, sleep=lambda _: None)
    queue.worker = worker
    client.app.state.services = replace(services, workflow_runs=worker)  # pyrefly: ignore[missing-attribute]
    return csrf, runner


def node(key: str, node_type: str, **settings: Any) -> dict:
    return {
        "version": 1,
        "key": key,
        "type": node_type,
        "title": key,
        "position": {"x": 0, "y": 0},
        "settings": settings,
    }


def edge(source: str, target: str, handle: str = "out") -> dict:
    return {"source": source, "handle": handle, "target": target}


def workflow(client: TestClient, csrf: dict[str, str], nodes: list[dict], edges: list[dict]) -> str:
    created = client.post(BASE, json={"name": f"wf-{len(nodes)}-{len(edges)}-{uuid4()}"}, headers=csrf).json()
    saved = client.put(
        f"{BASE}/{created['id']}/draft", json={"graph": {"version": 1, "nodes": nodes, "edges": edges}}, headers=csrf
    )
    assert saved.json()["problems"] == [], saved.json()
    return created["id"]


def confirmed(client: TestClient, csrf: dict[str, str], workflow_id: str, **values: Any) -> Any:
    url = f"{BASE}/{workflow_id}"
    body = {"expected_draft_updated_at": client.get(url).json()["draft_updated_at"], **values}
    planned = client.post(f"{url}/test-plan", json=body, headers=csrf)
    assert planned.status_code == 200, planned.text
    return client.post(
        f"{url}/test-run", json={**body, "plan_id": planned.json()["plan_id"], "confirm_actions": True}, headers=csrf
    )


def run(client: TestClient, csrf: dict[str, str], workflow_id: str, **body: Any) -> dict:
    started = confirmed(client, csrf, workflow_id, **body)
    assert started.status_code == 202, started.text
    return client.get(f"{BASE}/runs/{started.json()['run_id']}").json()


def by_key(result: dict) -> dict[str, dict]:
    return {n["key"]: n for n in result["nodes"]}


def test_news_like_workflow_runs_each_item_and_branches(client: TestClient) -> None:
    csrf, runner = setup(client, ['["https://a.example", "https://b.example"]', "Summary"])
    topic = {"type": "object", "properties": {"topic": {"type": "string"}}, "required": ["topic"]}
    nodes = [
        node("start", "start", inputs=topic),
        node("links", "llm", model=MODEL, message="Links about {{start.inputs.topic}}", json=True),
        node(
            "each",
            "for_each",
            list="{{links.json}}",
            step={"type": "llm", "settings": {"model": MODEL, "message": "Summarize {{item}} ({{index}})"}},
        ),
        node("post", "template", text="{{start.inputs.topic}}: {{each.results}}"),
        node("long", "condition", rules=[{"left": "{{post.text}}", "operator": "contains", "right": "Summary"}]),
        node("yes", "template", text="ok"),
        node("no", "template", text="empty"),
        node("end", "end", outputs=[{"name": "post", "value": "{{post.text}}"}]),
    ]
    edges = [
        edge("start", "links"),
        edge("links", "each"),
        edge("each", "post"),
        edge("post", "long"),
        edge("long", "yes", "true"),
        edge("long", "no", "false"),
        edge("yes", "end"),
        edge("no", "end"),
    ]
    workflow_id = workflow(client, csrf, nodes, edges)

    refused = client.post(f"{BASE}/{workflow_id}/runs", json={"test": True, "inputs": {}}, headers=csrf)
    assert (refused.status_code, refused.json()["code"]) == (422, "invalid_inputs")
    result = run(client, csrf, workflow_id, inputs={"topic": "AI"})

    assert result["status"] == "succeeded", result
    nodes_run = by_key(result)
    assert nodes_run["links"]["outputs"]["json"] == ["https://a.example", "https://b.example"]
    assert nodes_run["links"]["input_tokens"] == 7
    assert [i["status"] for i in nodes_run["each"]["outputs"]["items"]] == ["succeeded", "succeeded"]
    assert runner.requests[2].question == "Summarize https://b.example (1)"
    assert nodes_run["post"]["outputs"]["text"] == 'AI: ["Summary", "Summary"]'
    assert (nodes_run["yes"]["status"], nodes_run["no"]["status"]) == ("succeeded", "skipped")
    assert result["outputs"] == {"post": 'AI: ["Summary", "Summary"]'}
    assert result["version"] is None


def test_a_failed_step_retries_then_follows_its_error_branch(client: TestClient) -> None:
    csrf, runner = setup(client, ["not json"])
    nodes = [
        node("start", "start"),
        node("ask", "llm", model=MODEL, message="hi", json=True, retry=2, on_error="branch"),
        node("oops", "template", text="Failed: {{ask.error.code}}"),
        node("end", "end", outputs=[{"name": "said", "value": "{{oops.text}}"}]),
    ]
    edges = [edge("start", "ask"), edge("ask", "end"), edge("ask", "oops", "error"), edge("oops", "end")]
    result = run(client, csrf, workflow(client, csrf, nodes, edges))

    assert result["status"] == "succeeded", result
    ask = by_key(result)["ask"]
    assert (ask["status"], ask["handle"], ask["attempts"], ask["error_code"]) == ("failed", "error", 3, "invalid_json")
    assert len(runner.requests) == 3
    assert result["outputs"] == {"said": "Failed: invalid_json"}


def test_a_failure_without_an_error_branch_fails_the_run(client: TestClient) -> None:
    csrf, _ = setup(client, ["x"])
    nodes = [node("start", "start"), node("tool", "tool", tool="no_such_tool"), node("end", "end")]
    result = run(client, csrf, workflow(client, csrf, nodes, [edge("start", "tool"), edge("tool", "end")]))
    assert (result["status"], result["error_code"]) == ("failed", "tool_not_found")
    assert "end" not in by_key(result)


def test_a_tool_step_calls_a_workspace_tool(client: TestClient) -> None:
    csrf, _ = setup(client, ["x"])
    nodes = [
        node("start", "start"),
        node("now", "tool", tool="current_time", arguments={"timezone": "Asia/Ho_Chi_Minh"}),
        node("end", "end", outputs=[{"name": "time", "value": "{{now.text}}"}]),
    ]
    result = run(client, csrf, workflow(client, csrf, nodes, [edge("start", "now"), edge("now", "end")]))
    assert result["status"] == "succeeded", result
    assert result["outputs"]["time"]
    audit = client.get("/console/api/audit-events", params={"tool": "current_time"}).json()
    assert audit[0]["run_id"] == result["id"]


def test_published_runs_need_a_version_and_runs_are_listed(client: TestClient) -> None:
    csrf, _ = setup(client, ["x"])
    workflow_id = workflow(client, csrf, [node("start", "start"), node("end", "end")], [edge("start", "end")])
    unpublished = client.post(f"{BASE}/{workflow_id}/runs", json={}, headers=csrf)
    assert (unpublished.status_code, unpublished.json()["code"]) == (422, "workflow_not_published")

    client.post(f"{BASE}/{workflow_id}/publish", headers=csrf)
    started = client.post(f"{BASE}/{workflow_id}/runs", json={}, headers=csrf).json()
    listed = client.get(f"{BASE}/{workflow_id}/runs").json()
    assert [(r["id"], r["trigger"], r["version"], r["status"]) for r in listed] == [
        (started["run_id"], "manual", 1, "succeeded")
    ]
    assert client.post(f"{BASE}/runs/{started['run_id']}/stop", headers=csrf).status_code == 204


@dataclass
class Held:
    run_ids: list[WorkflowRunId] = field(default_factory=list)

    def enqueue(self, run_id: WorkflowRunId) -> None:
        self.run_ids.append(run_id)


def test_a_tool_step_left_running_by_a_dead_worker_is_not_called_again(client: TestClient) -> None:
    csrf, _ = setup(client, ["x"])
    nodes = [node("start", "start"), node("now", "tool", tool="current_time"), node("end", "end")]
    workflow_id = workflow(client, csrf, nodes, [edge("start", "now"), edge("now", "end")])
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    held = Held()
    worker = replace(services.workflow_runs, queue=held)
    client.app.state.services = replace(services, workflow_runs=worker)  # pyrefly: ignore[missing-attribute]
    confirmed(client, csrf, workflow_id)

    run_id = held.run_ids[0]
    store = worker.runs
    record = store.load(run_id)
    assert record is not None
    store.mark_running(run_id)
    store.begin_node(record, "start", {})
    store.finish_node(run_id, "start", NodeResult(record.start, "out"))
    store.begin_node(record, "now", {})  # the worker died here, during the call

    assert worker.advance(run_id)
    result = client.get(f"{BASE}/runs/{run_id}").json()
    assert (result["status"], result["error_code"]) == ("failed", "tool_outcome_unknown")
    pending = f"{BASE}/{workflow_id}/unknown-actions"
    unresolved = client.get(pending).json()
    assert [(row["run_id"], row["key"]) for row in unresolved] == [(str(run_id), "now")]
    blocked = confirmed(client, csrf, workflow_id)
    assert (blocked.status_code, blocked.json()["code"]) == (409, "outcome_unknown")
    endpoint = f"{BASE}/runs/{run_id}/reconcile/now"
    resolution = {"decision": "confirmed", "reason": "Verified against provider event log"}
    assert client.post(endpoint, headers=csrf, json=resolution).status_code == 204
    assert client.post(endpoint, headers=csrf, json=resolution).status_code == 409
    assert client.get(pending).json() == []
    assert held.run_ids == [run_id]
    assert client.get("/console/api/audit-events", params={"tool": "current_time"}).json() == []


def test_filter_preserves_provenance_and_rejects_invalid_rows(client: TestClient) -> None:
    csrf, runner = setup(client, [])
    rules = [{"path": ["score"], "kind": "number", "operator": "ge", "value": 75}]
    nodes = [
        node("start", "start"),
        node(
            "keep",
            "filter",
            source={"node_key": "start", "port": "out", "path": ["body", "rows"]},
            match="all",
            rules=rules,
        ),
        node(
            "check", "filter", source={"node_key": "keep", "port": "out", "path": ["items"]}, match="any", rules=rules
        ),
        node("end", "end"),
    ]
    key = workflow(client, csrf, nodes, [edge("start", "keep"), edge("keep", "check"), edge("check", "end")])
    record = client.get(f"{BASE}/{key}").json()
    catalog = {entry["type"]: entry for entry in record["catalog"]}
    assert catalog["filter"]["operators"]["number"]
    assert catalog["filter"]["mode"] == "collection"
    sample = {"rows": [{"score": 41}, {"score": 82}, {"score": 75}]}
    preview = client.post(
        f"{BASE}/preview/filter", headers=csrf, json={"settings": nodes[1]["settings"], "sample": {"body": sample}}
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["kept"] == 2
    assert [row["sources"][0]["index"] for row in preview.json()["items"]] == [1, 2]
    invalid = {"rows": [{"score": 41}, {"score": "82"}]}
    error = client.post(
        f"{BASE}/preview/filter", headers=csrf, json={"settings": nodes[1]["settings"], "sample": {"body": invalid}}
    ).json()
    assert error["error"] == "item_type_mismatch"
    assert "Item 2" in error["message"]
    assert "items" not in error
    result = run(client, csrf, key, body=sample)
    assert result["status"] == "succeeded", result
    steps = by_key(result)
    output = steps["keep"]["outputs"]
    assert (output["received"], output["kept"], output["removed"]) == (3, 2, 1)
    assert steps["check"]["outputs"]["items"] == output["items"]
    assert [row["sources"][0]["index"] for row in output["items"]] == [1, 2]
    failed = run(client, csrf, key, body={"rows": [{"score": 41}, {"score": "82"}]})
    assert by_key(failed)["keep"]["error_code"] == "item_type_mismatch"
    assert "check" not in by_key(failed)
    assert not runner.requests
