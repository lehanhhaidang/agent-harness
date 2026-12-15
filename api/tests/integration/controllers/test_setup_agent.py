"""The Setup Agent (spec P4-03): installed with the workspace, hidden from admins, kept at the shipped version."""

import json
from collections.abc import AsyncIterator
from dataclasses import replace

from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from sqlalchemy import Engine, text

from adapters.agent_runtime.pydantic_ai_runner import PydanticAIChatRunner
from extensions.application_services import ApplicationServices
from libs.caller import WorkspaceId
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.setup_agent.contracts import GuidePage, SetupAgentBundle
from tests.integration.controllers.test_approvals import HeldResumes
from tests.integration.controllers.test_v1_api import sign_in
from tests.integration.controllers.test_widget_chat import OWNER, InlineQueue, ready_app, sse


def services(client: TestClient) -> ApplicationServices:
    return client.app.state.services  # pyrefly: ignore[missing-attribute]


def managed(engine: Engine) -> dict:
    """The Setup Agent's rows, read around every admin API."""
    with engine.connect() as connection:
        app = connection.execute(text("SELECT id, managed_version FROM apps WHERE managed = 'setup_agent'")).one()
        role = connection.execute(text("SELECT id FROM app_roles WHERE app_id = :a"), {"a": app.id}).scalar_one()
        guide = connection.execute(text("SELECT id FROM knowledge_bases WHERE managed IS NOT NULL")).scalar_one()
        deployment = connection.execute(
            text("SELECT id, enabled FROM deployments WHERE app_id = :a AND kind = 'console'"), {"a": app.id}
        ).one()
        tools = connection.execute(text("SELECT tool FROM app_tool_attachments WHERE app_id = :a"), {"a": app.id})
    return {
        "app": str(app.id),
        "version": app.managed_version,
        "role": str(role),
        "guide": str(guide),
        "deployment": str(deployment.id),
        "enabled": deployment.enabled,
        "tools": sorted(t for (t,) in tools),
    }


def test_setup_installs_the_agent_as_the_admin_ui_assistant(client: TestClient, migrated_engine: Engine) -> None:
    """Items 3 and 8: a new workspace gets it, on, with its role, tools, and guide."""
    ready_app(client)
    csrf = sign_in(client)

    agent = managed(migrated_engine)

    assert agent["enabled"] is True
    assert {"create_app", "save_provider_key", "search_knowledge", "ask_user"} <= set(agent["tools"])
    assert len(agent["tools"]) == 16
    active = client.get("/console/api/deployments/console/active").json()["deployment"]
    assert (active["app_id"], active["role"]) == (agent["app"], "admin")
    shown = client.get(f"/widget/api/apps/{active['code']}").json()["appearance"]
    assert (shown["title"], shown["launcher_label"]) == ("Setup Agent", "Setup Agent")
    session = client.post("/console/api/deployments/console/session", headers=csrf)
    assert session.json()["caller"]["roles"] == ["admin"]


def test_nothing_in_the_admin_api_reaches_it(client: TestClient, migrated_engine: Engine) -> None:
    """Item 7: left out of lists, and `404` wherever its ids are named."""
    ready_app(client)
    csrf = sign_in(client)
    agent = managed(migrated_engine)

    assert "Setup Agent (built-in)" not in [a["name"] for a in client.get("/console/api/apps").json()]
    assert [kb for kb in client.get("/console/api/knowledge-bases").json() if kb["id"] == agent["guide"]] == []
    options = client.get("/console/api/knowledge-bases/role-options").json()
    assert agent["role"] not in [o["id"] for o in options]
    for path, code in (
        (f"/console/api/apps/{agent['app']}", "app_not_found"),
        (f"/console/api/apps/{agent['app']}/deployments", "app_not_found"),
        (f"/console/api/apps/{agent['app']}/tools", "app_not_found"),
        (f"/console/api/apps/roles/{agent['role']}/prompt", "role_not_found"),
        (f"/console/api/knowledge-bases/{agent['guide']}", "knowledge_base_not_found"),
        (f"/console/api/knowledge-bases/{agent['guide']}/documents", "knowledge_base_not_found"),
    ):
        response = client.get(path)
        assert (response.status_code, response.json()["code"]) == (404, code), path
    changed = client.patch(f"/console/api/deployments/{agent['deployment']}", json={"enabled": False}, headers=csrf)
    assert (changed.status_code, changed.json()["code"]) == (404, "deployment_not_found")
    played = client.post(f"/console/api/apps/roles/{agent['role']}/playground/session", headers=csrf)
    assert played.status_code == 404


def test_its_settings_choose_the_model_and_turn_it_off(client: TestClient) -> None:
    """Item 4."""
    ready_app(client)
    csrf = sign_in(client)

    assert client.get("/console/api/setup-agent").json() == {
        "enabled": True,
        "provider": "openai",
        "model": "gpt-4o-mini",
        "ready": True,
    }
    refused = client.put(
        "/console/api/setup-agent",
        json={"enabled": True, "model": {"provider": "openrouter", "model": "openai/gpt-4o"}},
        headers=csrf,
    )
    assert (refused.status_code, refused.json()["code"]) == (422, "provider_not_configured")
    off = client.put(
        "/console/api/setup-agent",
        json={"enabled": False, "model": {"provider": "openai", "model": "gpt-4o"}},
        headers=csrf,
    )
    assert off.json() == {"enabled": False, "provider": "openai", "model": "gpt-4o", "ready": True}
    assert client.get("/console/api/deployments/console/active").json() == {"deployment": None}


def test_without_a_key_the_admin_ui_shows_the_welcome(client: TestClient) -> None:
    """Item 1: nothing to answer with yet."""
    client.post("/console/api/setup", json=OWNER)
    sign_in(client)

    assert client.get("/console/api/setup-agent").json() == {
        "enabled": True,
        "provider": None,
        "model": None,
        "ready": False,
    }


def test_no_other_app_becomes_the_admin_ui_assistant(client: TestClient) -> None:
    """Item 9."""
    app = ready_app(client)
    csrf = sign_in(client)

    response = client.put(f"/console/api/apps/{app['id']}/deployments/console", json={"enabled": True}, headers=csrf)

    assert (response.status_code, response.json()["code"]) == (410, "console_reserved")


def test_a_release_overwrites_the_agent_but_keeps_the_admins_choices(
    client: TestClient, migrated_engine: Engine
) -> None:
    """Item 8: a new prompt and guide replace the old; `enabled` and the model stay; unchanged pages stay indexed."""
    ready_app(client)
    csrf = sign_in(client)
    client.put("/console/api/setup-agent", json={"enabled": False, "model": None}, headers=csrf)
    shipped = services(client).setup_agent
    workspace_id = WorkspaceId(client.get("/console/api/me").json()["workspace_id"])
    pages = (GuidePage("01-start.md", b"# Start\nSave a key."), GuidePage("02-apps.md", b"# Apps\nCreate an app."))

    def release(prompt: str, guide: tuple[GuidePage, ...]) -> None:
        tools = shipped.bundle(workspace_id).tools
        replace(shipped, bundle=lambda _: SetupAgentBundle(prompt, tools, guide)).ensure(workspace_id)

    release("Version one.", pages)
    first = documents(migrated_engine)
    release("Version two.", (pages[0], GuidePage("02-apps.md", b"# Apps\nCreate and publish an app.")))
    second = documents(migrated_engine)

    assert first["01-start.md"] == second["01-start.md"]
    assert first["02-apps.md"] != second["02-apps.md"]
    with migrated_engine.connect() as connection:
        prompts = connection.execute(
            text("SELECT content FROM prompt_versions WHERE role_id = :r ORDER BY version"),
            {"r": managed(migrated_engine)["role"]},
        ).scalars()
        assert list(prompts)[-2:] == ["Version one.", "Version two."]
    assert client.get("/console/api/setup-agent").json()["enabled"] is False


def documents(engine: Engine) -> dict[str, str]:
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT d.name, d.id FROM documents d JOIN knowledge_bases k ON k.id = d.knowledge_base_id "
                "WHERE k.managed IS NOT NULL"
            )
        )
        return {name: str(doc_id) for name, doc_id in rows}


def test_the_agent_sets_up_a_chatbot_by_chat(client: TestClient) -> None:
    """Item 5, with a scripted model: the owner asks, the agent creates an app, the owner confirms."""
    ready_app(client)
    csrf = sign_in(client)
    resumes = HeldResumes()

    async def stream(messages: list[ModelMessage], _: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        if not [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]:
            args = json.dumps({"name": "Shop bot", "provider": "openai", "model": "gpt-4o-mini"})
            yield {0: DeltaToolCall("create_app", json_args=args, tool_call_id="c0")}
            return
        yield "Your app is ready."

    runner = PydanticAIChatRunner(
        lambda *_: FunctionModel(stream_function=stream), GuardedOutboundHttp(OutboundPolicy())
    )
    current = services(client)
    approvals = replace(current.approvals, queue=resumes)
    worker = replace(current.chat_runs, model=runner, pauses=approvals)
    chat = replace(current.chat, queue=InlineQueue(worker), pauses=approvals)
    client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
        current, chat=chat, chat_runs=worker, approvals=approvals
    )
    token = client.post("/console/api/deployments/console/session", headers=csrf).json()["token"]
    auth = {"Authorization": f"Bearer {token}"}

    frames = sse(client.post("/widget/api/chat", json={"query": "Make a shop chatbot."}, headers=auth).text)
    [asked] = [data for _, event, data in frames if event == "input_required"]
    [request] = asked["requests"]
    path = f"/widget/api/runs/{asked['run_id']}/approvals/{request['request_id']}"
    assert client.post(path, json={"decision": "approve"}, headers=auth).status_code == 200
    while resumes.queued:
        assert worker.resume(resumes.queued.pop(0))

    assert "Shop bot" in [a["name"] for a in client.get("/console/api/apps").json()]
    assert client.get(f"/widget/api/runs/{asked['run_id']}", headers=auth).json()["answer"] == "Your app is ready."
