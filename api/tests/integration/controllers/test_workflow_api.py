"""Workflows called with an API key, over HTTP and MCP (spec W10-09): real PostgreSQL and Redis."""

from dataclasses import dataclass, replace
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from extensions.application_services import ApplicationServices
from services.workflows.run_contracts import WorkflowRunId
from tests.integration.controllers.test_v1_api import api_deployment, bearer, create_key, sign_in
from tests.integration.controllers.test_widget_chat import ready_app
from tests.integration.controllers.test_workflow_triggers import BASE, node

INPUTS = {
    "type": "object",
    "properties": {"order": {"type": "string", "title": "Order"}},
    "required": ["order"],
}
END = node("end", "end", outputs=[{"name": "said", "value": "{{start.inputs.order}} by {{start.caller.user_id}}"}])
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


@dataclass
class Inline:
    """Runs what is queued at once, or keeps it when `working` is off."""

    services: ApplicationServices
    working: bool = True

    def enqueue(self, run_id: WorkflowRunId) -> None:
        if self.working:
            self.services.workflow_runs.advance(run_id)


@dataclass
class Setting:
    client: TestClient
    csrf: dict[str, str]
    deployment: dict
    key: dict
    worker: Inline

    def workflow(self, label: str, *steps: dict, listed: bool = True) -> dict:
        """Publish, turn on, offer as a tool, and list on the deployment."""
        nodes = [node("start", "start", inputs=INPUTS), *(steps or (END,))]
        pairs = zip(nodes, nodes[1:], strict=False)
        graph = {
            "version": 1,
            "nodes": nodes,
            "edges": [{"source": a["key"], "handle": "out", "target": z["key"]} for a, z in pairs],
        }
        c, csrf = self.client, self.csrf
        made = c.post(BASE, json={"name": f"{label} {uuid4().hex[:6]}"}, headers=csrf).json()
        saved = c.put(f"{BASE}/{made['id']}/draft", json={"graph": graph}, headers=csrf).json()
        assert saved["problems"] == [], saved
        c.post(f"{BASE}/{made['id']}/publish", headers=csrf).raise_for_status()
        c.put(f"{BASE}/{made['id']}/enabled", json={"enabled": True}, headers=csrf).raise_for_status()
        body = {"workflow_id": made["id"], "name": label, "description": f"Does {label}."}
        tool = c.post("/console/api/workflow-tools", json=body, headers=csrf)
        assert tool.status_code == 201, tool.text
        if listed:
            self.list(tool.json()["id"])
        return tool.json()

    def list(self, *tool_ids: str) -> Any:
        url = f"/console/api/deployments/{self.deployment['id']}/workflows"
        return self.client.put(url, json={"workflow_tool_ids": list(tool_ids)}, headers=self.csrf)

    def start(self, tool: dict, headers: dict[str, str] | None = None, **body: Any) -> Any:
        body = {"inputs": {"order": "A1"}, "external_user_id": "u1", **body}
        url = f"/v1/workflows/{tool['tool_name']}/runs"
        return self.client.post(url, json=body, headers={**bearer(self.key), **(headers or {})})

    def read(self, run_id: str, user: str = "u1", key: dict | None = None) -> Any:
        url = f"/v1/workflows/runs/{run_id}?external_user_id={user}"
        return self.client.get(url, headers=bearer(key or self.key))

    def mcp(self, method: str, headers: dict[str, str] | None = None, user: str = "u1", **params: Any) -> Any:
        message = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        sent = {**bearer(self.key), **MCP_HEADERS, **(headers or {})}
        return self.client.post(f"/v1/mcp?external_user_id={user}", json=message, headers=sent)

    def tool(self, name: str, user: str = "u1", **arguments: Any) -> dict:
        answer = self.mcp("tools/call", user=user, name=name, arguments=arguments)
        assert answer.status_code == 200, answer.text
        return answer.json()["result"]


@pytest.fixture
def on(client: TestClient) -> Setting:
    app = ready_app(client)
    csrf = sign_in(client)
    deployment = api_deployment(client, app, csrf)
    key = create_key(client, deployment, csrf, name="Shop", identity_mode="server_key")
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    system = services.system_settings
    worker = Inline(services)
    runs = replace(services.workflow_runs, queue=worker)
    client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
        services, workflow_runs=runs, workflow_api=replace(services.workflow_api, runs=runs), system_settings=system
    )
    return Setting(client, csrf, deployment, key, worker)


def short_wait(on: Setting, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("controllers.v1.workflows.blocking_seconds", lambda _: 1)


def test_a_key_reaches_nothing_until_an_admin_lists_it(on: Setting) -> None:
    tool = on.workflow("Refund", listed=False)

    assert on.client.get("/v1/workflows", headers=bearer(on.key)).json() == []
    refused = on.start(tool)
    assert (refused.status_code, refused.json()["code"]) == (404, "workflow_not_found")

    assert on.list(tool["id"]).json() == {"workflow_tool_ids": [tool["id"]]}
    listed = on.client.get("/v1/workflows", headers=bearer(on.key)).json()
    assert [(w["name"], w["label"], w["description"]) for w in listed] == [
        (tool["tool_name"], "Refund", "Does Refund.")
    ]
    assert listed[0]["inputs"]["required"] == ["order"]


def test_a_call_waits_for_the_outputs(on: Setting) -> None:
    answer = on.start(on.workflow("Refund"))

    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert (body["status"], body["outputs"], body["error"]) == ("succeeded", {"said": "A1 by u1"}, None)
    assert on.read(body["run_id"]).json() == body


def test_a_call_need_not_wait(on: Setting) -> None:
    tool = on.workflow("Refund")
    on.worker.working = False

    answer = on.start(tool, response_mode="async")

    assert (answer.status_code, answer.json()["outputs"], answer.json()["error"]) == (202, {}, None)
    run_id = answer.json()["run_id"]
    assert on.read(run_id).status_code == 202
    on.worker.services.workflow_runs.advance(WorkflowRunId(run_id))
    assert (on.read(run_id).status_code, on.read(run_id).json()["status"]) == (200, "succeeded")


def test_when_time_runs_out_the_run_goes_on(on: Setting, monkeypatch: pytest.MonkeyPatch) -> None:
    tool = on.workflow("Refund")
    on.worker.working = False
    short_wait(on, monkeypatch)

    answer = on.start(tool)

    assert answer.status_code == 202
    assert answer.json()["status"] not in {"succeeded", "failed", "stopped"}


def test_only_the_admins_own_failure_text_is_passed_on(on: Setting) -> None:
    said = on.start(on.workflow("Refuse", node("stop", "stop_error", code="late", message="Too late to refund.")))
    broken = on.start(
        on.workflow("Break", node("bad", "http_request", url="http://127.0.0.1/secret"), node("end", "end"))
    )

    assert (said.status_code, said.json()["status"]) == (200, "failed")
    assert said.json()["error"] == {"code": "workflow_failed", "message": "Too late to refund."}
    assert broken.json()["error"] == {"code": "workflow_failed", "message": "The workflow failed."}
    assert "secret" not in broken.text


def test_wrong_inputs_start_nothing(on: Setting) -> None:
    answer = on.start(on.workflow("Refund"), inputs={"order": 5})

    assert (answer.status_code, answer.json()["code"]) == (422, "invalid_inputs")


def test_a_workflow_that_is_off_is_not_offered(on: Setting) -> None:
    tool = on.workflow("Refund")
    on.client.put(f"{BASE}/{tool['workflow_id']}/enabled", json={"enabled": False}, headers=on.csrf).raise_for_status()

    assert on.client.get("/v1/workflows", headers=bearer(on.key)).json() == []
    refused = on.start(tool)
    assert (refused.status_code, refused.json()["code"]) == (409, "workflow_off")
    assert "off" in on.tool(tool["tool_name"], order="A1")["content"][0]["text"]


def test_a_run_is_read_only_by_who_started_it(on: Setting) -> None:
    run_id = on.start(on.workflow("Refund")).json()["run_id"]
    other_app = on.client.post("/console/api/apps", json={"name": "Second"}, headers=on.csrf).json()
    other = create_key(
        on.client, api_deployment(on.client, other_app, on.csrf), on.csrf, name="B", identity_mode="server_key"
    )

    refused = [on.read(run_id, user="u2"), on.read(run_id, key=other), on.read(str(uuid4()))]
    assert {(r.status_code, r.json()["code"]) for r in refused} == {(404, "workflow_run_not_found")}


def test_runs_started_elsewhere_stay_with_admins(on: Setting) -> None:
    tool = on.workflow("Refund")
    began = on.client.post(f"{BASE}/{tool['workflow_id']}/runs", json={"inputs": {"order": "B"}}, headers=on.csrf)
    assert began.is_success, began.text

    assert on.read(began.json()["run_id"]).status_code == 404


def test_the_same_idempotency_key_is_the_same_run(on: Setting) -> None:
    tool, repeat = on.workflow("Refund"), {"Idempotency-Key": "order-1"}
    first = on.start(tool, repeat).json()["run_id"]

    assert on.start(tool, repeat).json()["run_id"] == first
    assert on.start(tool, repeat, external_user_id="u2").json()["run_id"] != first
    assert on.start(tool).json()["run_id"] != first
    changed = on.start(tool, repeat, inputs={"order": "A2"})
    assert (changed.status_code, changed.json()["code"]) == (422, "idempotency_key_reused")


def test_starts_count_in_the_rate_limit_of_the_key(on: Setting) -> None:
    tool = on.workflow("Refund")
    url = f"/console/api/deployments/{on.deployment['id']}/rate-limits"
    limits = on.client.get(url).json()
    values = {**limits.get("values", {}), "messages_per_api_key_per_minute": 1}
    on.client.put(url, json=values, headers=on.csrf).raise_for_status()

    first, second = on.start(tool), on.start(tool)

    assert (first.status_code, second.status_code) == (200, 429)
    assert int(second.headers["Retry-After"]) > 0
    assert on.tool(tool["tool_name"], order="A1")["isError"] is True


def test_a_listed_workflow_is_not_deleted(on: Setting) -> None:
    tool = on.workflow("Refund")

    refused = on.client.delete(f"{BASE}/{tool['workflow_id']}", headers=on.csrf)
    assert (refused.status_code, refused.json()["code"]) == (409, "workflow_in_use")
    on.list()
    assert on.client.delete(f"{BASE}/{tool['workflow_id']}", headers=on.csrf).status_code == 204


def test_only_tools_of_the_workspace_and_api_deployments_can_be_listed(on: Setting) -> None:
    unknown = on.list(str(uuid4()))
    assert (unknown.status_code, unknown.json()["code"]) == (404, "workflow_tool_not_found")


def test_mcp_lists_and_calls_the_workflows(on: Setting) -> None:
    tool = on.workflow("Refund")
    on.workflow("Hidden", listed=False)

    hello = on.mcp(
        "initialize",
        protocolVersion="2025-06-18",
        capabilities={},
        clientInfo={"name": "test", "version": "1"},
    )
    assert hello.status_code == 200, hello.text
    assert "tools" in hello.json()["result"]["capabilities"]
    listed = on.mcp("tools/list").json()["result"]["tools"]
    assert [t["name"] for t in listed] == [tool["tool_name"], "get_workflow_run"]
    assert listed[0]["inputSchema"]["required"] == ["order"]

    result = on.tool(tool["tool_name"], order="A1")
    assert (result["isError"], result["structuredContent"]["outputs"]) == (False, {"said": "A1 by u1"})


def test_mcp_failures_are_results_the_model_reads(on: Setting) -> None:
    stop = on.workflow("Refuse", node("stop", "stop_error", code="late", message="Too late to refund."))
    hidden = on.workflow("Hidden", listed=False)
    on.list(stop["id"])

    failed = on.tool(stop["tool_name"], order="A1")
    assert failed["isError"] is True
    assert "Too late to refund." in failed["content"][0]["text"]
    assert on.tool(stop["tool_name"], order=5)["isError"] is True
    assert on.tool(hidden["tool_name"], order="A1")["isError"] is True


def test_mcp_reads_a_slow_run_later(on: Setting, monkeypatch: pytest.MonkeyPatch) -> None:
    tool = on.workflow("Refund")
    on.worker.working = False
    short_wait(on, monkeypatch)

    slow = on.tool(tool["tool_name"], order="A1")
    run_id = slow["structuredContent"]["run_id"]
    assert (slow["isError"], "get_workflow_run" in slow["content"][0]["text"]) == (False, True)

    on.worker.services.workflow_runs.advance(WorkflowRunId(run_id))
    assert on.tool("get_workflow_run", run_id=run_id)["structuredContent"]["status"] == "succeeded"
    assert on.tool("get_workflow_run", user="u2", run_id=run_id)["isError"] is True
    assert on.tool("get_workflow_run", run_id="nonsense")["isError"] is True


def test_mcp_refuses_browsers_and_bad_keys(on: Setting) -> None:
    page = on.mcp("tools/list", {"Origin": "https://evil.example"})
    wrong = on.mcp("tools/list", {"Authorization": "Bearer harness_sk_no"})

    assert (page.status_code, page.json()["code"]) == (403, "origin_not_allowed")
    assert (wrong.status_code, wrong.headers["WWW-Authenticate"]) == (401, "Bearer")
    assert on.client.get("/v1/mcp", headers=bearer(on.key)).status_code == 405
