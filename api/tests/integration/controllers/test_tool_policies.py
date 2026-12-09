"""Tools of an app end to end (spec P3-06): real PostgreSQL and Redis, the widget, and a scripted model.

The model calls `calculate`, a native tool that needs no network.
"""

import json
from collections.abc import AsyncIterator
from dataclasses import replace

from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from sqlalchemy import Engine, text

from adapters.agent_runtime.pydantic_ai_runner import PydanticAIChatRunner
from extensions.application_services import ApplicationServices
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from tests.integration.controllers.test_app_tools import signed_in
from tests.integration.controllers.test_widget_chat import InlineQueue, ready_app, sse, widget_token


def calculating_model(client: TestClient) -> list[list[str]]:
    """Answers with the result of `calculate` when it is offered, else says so. Returns the tools of each request."""
    offered: list[list[str]] = []

    async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        offered.append([t.name for t in info.function_tools])
        if len(messages) == 1 and info.function_tools:
            yield {0: DeltaToolCall(name="calculate", json_args='{"expression": "6 * 7"}', tool_call_id="c1")}
        else:
            yield "The answer is ready." if info.function_tools else "I have no tools."

    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    runner = PydanticAIChatRunner(
        lambda *_: FunctionModel(stream_function=stream), GuardedOutboundHttp(OutboundPolicy())
    )
    worker = replace(services.chat_runs, model=runner)
    chat = replace(services.chat, queue=InlineQueue(worker))
    client.app.state.services = replace(services, chat=chat, chat_runs=worker)  # pyrefly: ignore[missing-attribute]
    return offered


def guest_role(client: TestClient, app: dict) -> str:
    roles = client.get(f"/console/api/apps/{app['id']}/roles").json()
    return next(r["id"] for r in roles if r["name"] == "guest")


def last_calls(engine: Engine) -> list[dict]:
    with engine.connect() as conn:
        stored = conn.execute(text("SELECT tool_calls FROM messages ORDER BY created_at DESC LIMIT 1")).scalar_one()
    return stored if isinstance(stored, list) else json.loads(stored)


def test_a_role_gets_a_tool_only_when_an_admin_allows_it(client: TestClient, migrated_engine: Engine) -> None:
    app = ready_app(client)
    csrf = signed_in(client)
    guest, path = guest_role(client, app), f"/console/api/apps/{app['id']}/tools"
    offered = calculating_model(client)

    def ask() -> list[str]:
        answer = client.post("/widget/api/chat", json={"query": "6 * 7?"}, headers=widget_token(client, app))
        return [event for _, event, _ in sse(answer.text)]

    ask()
    attached = client.post(path, json={"tool": "calculate"}, headers=csrf)
    assert attached.status_code == 201
    assert attached.json()["modes"] == {guest: {"mode": "blocked", "condition": None}}
    ask()
    assert offered == [[], []]

    allowed = client.patch(f"{path}/calculate", json={"modes": {guest: {"mode": "allow"}}}, headers=csrf)
    assert allowed.json()["modes"][guest]["mode"] == "allow"
    events = ask()
    assert offered[2] == ["calculate"]
    assert [e for e in events if e.startswith("tool_")] == ["tool_call_started", "tool_call_finished"]
    [call] = last_calls(migrated_engine)
    assert (call["tool"], call["status"], "42" in call["result"]) == ("calculate", "succeeded", True)

    condition = {"match": "any", "rules": [{"argument": "expression", "operator": "contains", "value": "*"}]}
    waits = {"modes": {guest: {"mode": "approval", "condition": condition}}}
    assert client.patch(f"{path}/calculate", json=waits, headers=csrf).json()["modes"][guest]["condition"] == condition
    events_of_a_waiting_run = ask()
    assert last_calls(migrated_engine) == []
    assert events_of_a_waiting_run[-1] == "input_required"

    client.put(f"{path}/limits", json={"max_tool_calls": 0}, headers=csrf)
    ask()
    assert offered[-1] == []

    assert client.delete(f"{path}/calculate", headers=csrf).status_code == 204
    assert client.get(path).json()["tools"] == []


def test_policy_errors_readiness_and_suggestions(client: TestClient) -> None:
    app = ready_app(client)
    csrf = signed_in(client)
    guest, path = guest_role(client, app), f"/console/api/apps/{app['id']}/tools"

    def code(body: dict) -> tuple[int, str]:
        answer = client.post(path, json=body, headers=csrf)
        return answer.status_code, answer.json()["code"]

    rule = {"argument": "nope", "operator": "=", "value": 1}
    asks = {"mode": "approval", "condition": {"match": "any", "rules": [rule]}}
    assert code({"tool": "nope"}) == (422, "tool_not_available")
    assert code({"tool": "http_request"}) == (422, "invalid_tool_settings")
    assert code({"tool": "calculate", "modes": {guest: asks}}) == (422, "invalid_condition")
    assert code({"tool": "calculate", "timeout_seconds": 31}) == (422, "invalid_tool_policy")
    confirm = {"tool": "calculate", "approver": "end_user", "modes": {guest: {"mode": "approval"}}}
    assert code(confirm) == (422, "end_user_approval_needs_identity")
    assert client.patch(f"{path}/calculate", json={}, headers=csrf).json()["code"] == "tool_not_attached"

    headers = "X-Key: 1234567890"
    settings = {"allowed_hosts": "api.example.com", "headers": headers}
    created = client.post(path, json={"tool": "http_request", "settings": settings}, headers=csrf)
    assert created.status_code == 201
    assert headers not in created.text
    assert code({"tool": "http_request", "settings": settings}) == (409, "tool_already_attached")
    client.post(path, json={"tool": "tavily_search", "display_label": "Search"}, headers=csrf)

    tools = {t["tool"]: t for t in client.get(path).json()["tools"]}
    assert (tools["tavily_search"]["unavailable"], tools["tavily_search"]["display_label"]) == (
        "missing_credentials",
        "Search",
    )
    readiness = client.get(f"/console/api/apps/{app['id']}/readiness").json()
    found = {(c["code"], c["status"], c["subject"]["id"]) for c in readiness["checks"]}
    assert ("tool_unavailable", "blocked", "tavily_search") in found
    assert ("tool_unavailable", "done", "http_request") in found
    available = {t["tool"]: t for t in client.get(f"{path}/available").json()}
    assert available["http_request"]["attached"]
    assert available["wikipedia_search"]["suggested_modes"][guest]["mode"] == "blocked"


def test_deleting_an_import_detaches_its_tools(client: TestClient) -> None:
    app = ready_app(client)
    csrf = signed_in(client)
    path = f"/console/api/apps/{app['id']}/tools"
    form = {"name": "Weather", "description": "Weather now.", "method": "GET", "url": "https://w.example.com/now"}
    created = client.post("/console/api/http-tools", json=form, headers=csrf).json()
    client.post(path, json={"tool": "http__weather"}, headers=csrf)

    changed = {**form, "description": "Weather tomorrow."}
    client.put(f"/console/api/http-tools/{created['id']}", json=changed, headers=csrf)
    assert [t["changed"] for t in client.get(path).json()["tools"]] == [True]
    client.delete(f"/console/api/tool-imports/{created['id']}", headers=csrf)

    assert client.get(path).json()["tools"] == []


def test_tool_policies_need_an_admin_session_and_an_app_of_the_workspace(client: TestClient) -> None:
    unknown = "/console/api/apps/00000000-0000-0000-0000-000000000001/tools"
    assert client.get(unknown).status_code == 401
    ready_app(client)
    signed_in(client)
    assert client.get(unknown).json()["code"] == "app_not_found"
