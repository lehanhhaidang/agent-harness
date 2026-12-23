"""Deleting an agent end to end (spec W-delete-agent): real PostgreSQL and Redis, scripted models."""

from collections.abc import Callable
from dataclasses import replace
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from models import App, Document, KnowledgeBase, MessageAttachment, UploadedFile
from services.chat.contracts import ModelRequest, ModelResult, NewRun, RunId
from services.files.contracts import FileKey
from tests.integration.controllers import test_evaluation
from tests.integration.controllers.test_approvals import World as ApprovalWorld
from tests.integration.controllers.test_console_apps import create_app, signed_in
from tests.integration.controllers.test_member_role import STAFF, sign_in
from tests.integration.controllers.test_workflow_runs import BASE, MODEL, edge, node

APPS = "/console/api/apps"


def deleted(client: TestClient, csrf: dict[str, str], app_id: str) -> Any:
    return client.delete(f"{APPS}/{app_id}", headers=csrf)


def users(client: TestClient, csrf: dict[str, str], app_id: str) -> list[tuple[str, str]]:
    """What a refused delete names; the preview must say the same."""
    refused = deleted(client, csrf, app_id)
    assert (refused.status_code, refused.json()["code"]) == (409, "app_in_use"), refused.text
    assert client.get(f"{APPS}/{app_id}/deletion").json()["used_by"] == refused.json()["used_by"]
    assert client.get(f"{APPS}/{app_id}").status_code == 200
    return [(use["kind"], use["name"]) for use in refused.json()["used_by"]]


def as_tool(client: TestClient, csrf: dict[str, str], app: dict) -> dict:
    body = {"app_id": app["id"], "name": app["name"], "description": "Ask it."}
    created = client.post("/console/api/app-tools", json=body, headers=csrf)
    assert created.status_code == 201, created.text
    return created.json()


def step(key: str, **settings: Any) -> dict:
    return node(key, "agent", message="Hi", **settings)


def save_draft(client: TestClient, csrf: dict[str, str], workflow_id: str, middle: dict) -> None:
    graph = {
        "version": 1,
        "nodes": [node("start", "start"), middle, node("end", "end")],
        "edges": [edge("start", middle["key"]), edge(middle["key"], "end")],
    }
    saved = client.put(f"{BASE}/{workflow_id}/draft", json={"graph": graph}, headers=csrf)
    assert saved.status_code == 200, saved.text


def new_workflow(client: TestClient, csrf: dict[str, str], name: str) -> str:
    return client.post(BASE, json={"name": name}, headers=csrf).json()["id"]


def count(engine: Engine, statement: str, **values: object) -> int:
    with engine.connect() as connection:
        return connection.execute(text(f"SELECT count(*) FROM {statement}"), values).scalar_one()


def test_an_unused_agent_goes_with_its_conversations_and_leaves_an_audit_event(
    client: TestClient, migrated_engine: Engine
) -> None:
    """Examples 1, 11, 13 and 14. One of the runs waits for an approval."""
    world = ApprovalWorld(client)
    app_id = world.app["id"]
    waiting = world.ask()
    world.ask("binh")

    preview = client.get(f"{APPS}/{app_id}/deletion").json()
    assert (preview["used_by"], preview["conversation_count"]) == ([], 2)
    assert {c["kind"] for c in preview["channels"]} == {"widget", "api"}
    assert world.inbox()["pending"] == 2

    assert deleted(client, world.csrf, app_id).status_code == 204

    assert client.get(f"{APPS}/{app_id}").status_code == 404
    assert deleted(client, world.csrf, app_id).json()["code"] == "app_not_found"
    assert world.inbox() == {"approvals": [], "pending": 0}
    for table in ("conversations", "messages", "deployments", "prompt_versions", "app_tool_attachments"):
        assert count(migrated_engine, f"{table} WHERE app_id = :a", a=app_id) == 0, table
    assert count(migrated_engine, "run_states") == 0
    [event] = world.audit(action="agent.deleted")
    assert (event["app_id"], event["details"]) == (app_id, {"name": world.app["name"]})
    assert "approval.requested" in world.actions(waiting["run_id"])


def test_a_workflow_that_uses_the_agent_keeps_it(client: TestClient) -> None:
    """Examples 2 and 3: the draft or the live version counts, an older version does not."""
    csrf = signed_in(client)
    app, other = create_app(client, csrf), create_app(client, csrf, "Other")
    key = new_workflow(client, csrf, "Daily report")

    save_draft(client, csrf, key, step("ask", mode="use", agent_id=app["id"]))
    assert users(client, csrf, app["id"]) == [("workflow", "Daily report")]
    published = client.post(f"{BASE}/{key}/publish", headers=csrf)
    assert published.status_code in (200, 201), published.text
    save_draft(client, csrf, key, step("ask", mode="use", agent_id=other["id"]))
    assert users(client, csrf, app["id"]) == [("workflow", "Daily report")]

    client.post(f"{BASE}/{key}/publish", headers=csrf)
    assert deleted(client, csrf, app["id"]).status_code == 204


def test_steps_that_call_the_agent_as_a_tool_keep_it(client: TestClient) -> None:
    """Example 5."""
    csrf = signed_in(client)
    app = create_app(client, csrf)
    name = as_tool(client, csrf, app)["tool_name"]
    direct, defined = new_workflow(client, csrf, "A direct"), new_workflow(client, csrf, "B defined")

    save_draft(client, csrf, direct, node("call", "tool", tool=name, arguments={}))
    helper = step("help", mode="define", model=MODEL, instructions="Help.", tools=[{"name": name}])
    save_draft(client, csrf, defined, helper)

    assert users(client, csrf, app["id"]) == [("workflow", "A direct"), ("workflow", "B defined")]


def test_an_agent_that_calls_it_keeps_it_but_not_the_other_way_round(client: TestClient) -> None:
    """Example 4. A tool nobody uses goes with the agent."""
    csrf = signed_in(client)
    app, caller = create_app(client, csrf, "HR"), create_app(client, csrf, "Front desk")
    tool = as_tool(client, csrf, app)["tool_name"]
    attached = client.post(f"{APPS}/{caller['id']}/tools", json={"tool": tool}, headers=csrf)
    assert attached.status_code == 201, attached.text

    assert users(client, csrf, app["id"]) == [("agent", "Front desk")]
    assert deleted(client, csrf, caller["id"]).status_code == 204
    assert deleted(client, csrf, app["id"]).status_code == 204
    assert client.get("/console/api/app-tools").json() == []


def test_an_evaluation_keeps_the_agent_until_it_ends(client: TestClient) -> None:
    """Example 6."""
    world = test_evaluation.World(client)
    run = world.start(world.upload().json()["id"]).json()
    app_id = world.app["id"]

    assert users(client, world.csrf, app_id) == [("evaluation", "Basics")]
    world.work()
    assert deleted(client, world.csrf, app_id).status_code == 204
    assert world.detail(run["id"])["app_name"] == world.app["name"]


def test_files_only_its_chats_used_are_removed(client: TestClient, migrated_engine: Engine) -> None:
    """Example 9: a file a document also uses stays."""
    world = ApprovalWorld(client)
    run_id, app_id = UUID(world.ask()["run_id"]), UUID(world.app["id"])
    files = world.services.files.store
    with Session(migrated_engine) as session, session.begin():
        workspace = session.scalars(select(App.workspace_id).where(App.id == app_id)).one()
        base = KnowledgeBase(workspace_id=workspace, name="Handbook")
        session.add(base)
        keys = [FileKey(f"files/{workspace}/{uuid4()}.txt") for _ in range(2)]
        rows = []
        for position, key in enumerate(keys):
            files.save(key, b"hello")
            row = UploadedFile(
                workspace_id=workspace,
                storage_key=key,
                name="a.txt",
                extension="txt",
                size_bytes=5,
                content_hash="a" * 64,
            )
            rows.append(row)
            session.add(row)
            session.flush()
            session.add(
                MessageAttachment(
                    workspace_id=workspace, app_id=app_id, message_id=run_id, file_id=row.id, position=position
                )
            )
        session.add(
            Document(workspace_id=workspace, knowledge_base_id=base.id, file_id=rows[1].id, name="a.txt", position=1)
        )

    assert deleted(client, world.csrf, world.app["id"]).status_code == 204

    assert [files.exists(key) for key in keys] == [False, True]
    assert [count(migrated_engine, "files WHERE storage_key = :k", k=key) for key in keys] == [0, 1]


def test_the_platforms_own_agents_cannot_be_deleted(client: TestClient, migrated_engine: Engine) -> None:
    """Example 12. They look missing, as on every route (spec P4-03, item 7)."""
    csrf = signed_in(client)
    with Session(migrated_engine) as session, session.begin():
        setup = session.scalars(select(App).where(App.managed == "setup_agent")).one()
        hidden = App(workspace_id=setup.workspace_id, name="Workflow step", managed="workflow_agent")
        session.add(hidden)
        session.flush()
        setup_id, hidden_id = str(setup.id), str(hidden.id)

    for app_id in (setup_id, hidden_id):
        for response in (deleted(client, csrf, app_id), client.get(f"{APPS}/{app_id}/deletion")):
            assert (response.status_code, response.json()["code"]) == (404, "app_not_found")
    assert count(migrated_engine, "apps WHERE managed IS NOT NULL") == 2


def test_members_may_not_delete(client: TestClient) -> None:
    """Example 13."""
    csrf = signed_in(client)
    app = create_app(client, csrf)
    client.post("/console/api/members", json=STAFF, headers=csrf)

    member = sign_in(client, STAFF["email"], STAFF["password"])

    assert deleted(client, member, app["id"]).status_code == 403


def test_a_run_in_progress_ends_quietly_when_its_agent_is_deleted(client: TestClient) -> None:
    """Example 10: the delete happens while the model answers, just before it calls a tool."""
    world = ApprovalWorld(client)
    worker = world.services.chat_runs
    earlier = worker.runs.load(RunId(UUID(world.ask()["run_id"])))
    assert earlier is not None
    assert worker.nested is not None
    conversation = worker.nested.start_conversation(earlier.owner)
    run_id = worker.nested.create_run(earlier.owner, conversation, NewRun(query="How much?", variables={}))
    asked: list[ModelRequest] = []

    class DeletingModel:
        def run(self, request: ModelRequest, sink: Callable[[Any], bool]) -> ModelResult:
            asked.append(request)
            assert deleted(client, world.csrf, world.app["id"]).status_code == 204
            assert request.should_stop is not None
            assert request.should_stop()
            return worker.model.run(request, sink)

    replace(worker, model=DeletingModel()).execute(run_id)

    assert len(asked) == 1
    assert worker.runs.load(run_id) is None
