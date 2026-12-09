"""Apps as tools end to end (spec P3-04, items 9-12): real PostgreSQL and Redis, a scripted model.

A widget chat on the Support app creates the calling run; the HR app is then called as a tool from it.
"""

from dataclasses import replace
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from adapters.agent_runtime.pydantic_ai_runner import PydanticAIChatRunner
from enums.tools import ToolErrorCode
from extensions.application_services import ApplicationServices
from libs.caller import AppId, RoleId, WorkspaceId
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.chat.contracts import ToolCall
from services.retrieval.contracts import Requester
from services.tools.contracts import ToolContext
from tests.fakes.chat import scripted_model
from tests.integration.controllers.test_widget_chat import ready_app, sse, use_scripted_model, widget_token

OWNER = {"email": "owner@example.com", "password": "owner-password"}


def signed_in(client: TestClient) -> dict[str, str]:
    client.post("/console/api/login", json=OWNER)
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def hr_app(client: TestClient, csrf: dict[str, str]) -> tuple[dict, dict]:
    app = client.post(
        "/console/api/apps", json={"name": "HR", "model": {"provider": "openai", "model": "gpt-test"}}, headers=csrf
    ).json()
    role = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": "staff"}, headers=csrf).json()
    prompt = f"/console/api/apps/roles/{role['id']}/prompt"
    client.put(f"{prompt}/draft", json={"content": "You answer HR questions."}, headers=csrf)
    client.post(f"{prompt}/publish", headers=csrf)
    return app, role


def calling_run(client: TestClient, support: dict) -> str:
    use_scripted_model(client, ["Let me check."])
    frames = sse(
        client.post("/widget/api/chat", json={"query": "Leave days?"}, headers=widget_token(client, support)).text
    )
    return frames[1][2]["run_id"]


def nested_worker(client: TestClient, answer: str) -> ApplicationServices:
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    worker = replace(
        services.chat_runs, model=PydanticAIChatRunner(scripted_model([answer]), GuardedOutboundHttp(OutboundPolicy()))
    )
    return replace(services, app_tools=replace(services.app_tools, chat=worker))


def test_an_app_tool_runs_the_other_app_as_its_role_and_stores_a_linked_run(
    client: TestClient, migrated_engine: Engine
) -> None:
    support = ready_app(client)
    csrf = signed_in(client)
    hr, staff = hr_app(client, csrf)
    created = client.post(
        "/console/api/app-tools",
        json={"app_id": hr["id"], "run_as_role_id": staff["id"], "name": "HR", "description": "Ask the HR assistant."},
        headers=csrf,
    )
    assert created.status_code == 201
    assert (created.json()["tool_name"], created.json()["run_as_role"]) == ("app__hr", "staff")
    parent = calling_run(client, support)
    with migrated_engine.connect() as conn:
        workspace = conn.execute(
            text("SELECT workspace_id FROM apps WHERE id = :id"), {"id": support["id"]}
        ).scalar_one()
    context = ToolContext(
        workspace_id=WorkspaceId(UUID(str(workspace))),
        app_id=AppId(UUID(support["id"])),
        requester=Requester(role_ids=(RoleId(UUID(int=1)),)),
        run_id=UUID(parent),
    )

    tool = nested_worker(client, "Staff get 12 days.").app_tools.run_tool("app__hr", context)
    assert tool is not None
    outcome = tool.invoke(ToolCall(call_id="c1", arguments={"question": "How many leave days do staff get?"}))

    assert outcome.text == "Staff get 12 days."
    with migrated_engine.connect() as conn:
        nested = conn.execute(
            text(
                "SELECT m.app_id, m.role, m.role_ids, m.query, m.status, d.kind FROM messages m "
                "JOIN deployments d ON d.id = m.deployment_id WHERE m.parent_run_id = :parent"
            ),
            {"parent": parent},
        ).one()
    assert (str(nested.app_id), nested.role, nested.query, nested.status, nested.kind) == (
        hr["id"],
        "staff",
        "How many leave days do staff get?",
        "succeeded",
        "app_tool",
    )
    assert nested.role_ids == [staff["id"]]
    kinds = [d["kind"] for d in client.get(f"/console/api/apps/{hr['id']}/deployments").json()]
    assert "app_tool" not in kinds


def test_an_app_cannot_call_itself(client: TestClient, migrated_engine: Engine) -> None:
    support = ready_app(client)
    csrf = signed_in(client)
    roles = client.get(f"/console/api/apps/{support['id']}/roles").json()
    guest = next(r for r in roles if r["name"] == "guest")
    client.post(
        "/console/api/app-tools",
        json={"app_id": support["id"], "run_as_role_id": guest["id"], "name": "Self", "description": "Me."},
        headers=csrf,
    )
    parent = calling_run(client, support)
    with migrated_engine.connect() as conn:
        workspace = conn.execute(
            text("SELECT workspace_id FROM apps WHERE id = :id"), {"id": support["id"]}
        ).scalar_one()
    context = ToolContext(
        workspace_id=WorkspaceId(UUID(str(workspace))),
        app_id=AppId(UUID(support["id"])),
        requester=Requester(role_ids=()),
        run_id=UUID(parent),
    )

    tool = nested_worker(client, "never").app_tools.run_tool("app__self", context)
    assert tool is not None
    outcome = tool.invoke(ToolCall(call_id="c1", arguments={"question": "Hi?"}))

    assert outcome.error_code == ToolErrorCode.APP_TOOL_LOOP


def test_app_tool_admin_endpoints(client: TestClient) -> None:
    ready_app(client)
    csrf = signed_in(client)
    hr, staff = hr_app(client, csrf)
    other, _ = hr_app_named(client, csrf, "Finance")
    body = {"app_id": hr["id"], "run_as_role_id": staff["id"], "name": "HR", "description": "Ask HR."}

    created = client.post("/console/api/app-tools", json=body, headers=csrf).json()
    taken = client.post("/console/api/app-tools", json=body, headers=csrf)
    wrong_role = client.post("/console/api/app-tools", json={**body, "name": "X", "app_id": other["id"]}, headers=csrf)
    updated = client.put(
        f"/console/api/app-tools/{created['id']}", json={**body, "description": "HR policy."}, headers=csrf
    )
    moved = client.put(f"/console/api/app-tools/{created['id']}", json={**body, "app_id": other["id"]}, headers=csrf)

    assert (taken.status_code, taken.json()["code"]) == (409, "tool_name_taken")
    assert (wrong_role.status_code, wrong_role.json()["code"]) == (422, "app_tool_invalid")
    assert updated.json()["description"] == "HR policy."
    assert moved.json()["code"] == "app_tool_invalid"
    assert [t["tool_name"] for t in client.get("/console/api/app-tools").json()] == ["app__hr"]
    assert client.delete(f"/console/api/app-tools/{created['id']}", headers=csrf).status_code == 204
    assert client.get(f"/console/api/app-tools/{created['id']}").json()["code"] == "app_tool_not_found"


def hr_app_named(client: TestClient, csrf: dict[str, str], name: str) -> tuple[dict, dict]:
    app = client.post(
        "/console/api/apps", json={"name": name, "model": {"provider": "openai", "model": "gpt-test"}}, headers=csrf
    ).json()
    role = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": "staff"}, headers=csrf).json()
    return app, role
