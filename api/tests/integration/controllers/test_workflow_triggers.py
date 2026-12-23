"""Schedules, webhooks, and run retention (spec P4-05, items 4 and 14): real PostgreSQL and Redis."""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from extensions.application_services import ApplicationServices
from libs.clock import utcnow
from models import Workflow, Workspace
from repositories.workflows.workflow_repository import SqlWorkflowStore
from services.workflows.run_contracts import WorkflowRunId
from tests.integration.controllers.test_console_auth import run_setup, sign_in

BASE = "/console/api/workflows"


@dataclass
class Held:
    run_ids: list[WorkflowRunId] = field(default_factory=list)

    def enqueue(self, run_id: WorkflowRunId) -> None:
        self.run_ids.append(run_id)


def node(key: str, node_type: str, **settings: Any) -> dict:
    return {
        "version": 1,
        "key": key,
        "type": node_type,
        "title": key,
        "position": {"x": 0, "y": 0},
        "settings": settings,
    }


def graph(start: dict) -> dict:
    return {
        "version": 1,
        "nodes": [node("start", "start", **start), node("say", "template", text="{{start.body}}"), node("end", "end")],
        "edges": [
            {"source": "start", "handle": "out", "target": "say"},
            {"source": "say", "handle": "out", "target": "end"},
        ],
    }


def setup(client: TestClient) -> tuple[dict[str, str], Held]:
    run_setup(client)
    csrf = {"X-CSRF-Token": sign_in(client)}
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    held = Held()
    client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
        services, workflow_runs=replace(services.workflow_runs, queue=held)
    )
    return csrf, held


def published(client: TestClient, csrf: dict[str, str], start: dict) -> str:
    workflow = client.post(BASE, json={"name": f"wf-{uuid4().hex[:8]}"}, headers=csrf).json()
    saved = client.put(f"{BASE}/{workflow['id']}/draft", json={"graph": graph(start)}, headers=csrf).json()
    assert saved["problems"] == [], saved
    assert client.post(f"{BASE}/{workflow['id']}/publish", headers=csrf).status_code == 201
    assert client.put(f"{BASE}/{workflow['id']}/enabled", json={"enabled": True}, headers=csrf).status_code == 200
    return workflow["id"]


def test_schedules_are_checked_before_publishing(client: TestClient) -> None:
    csrf, _ = setup(client)
    workflow = client.post(BASE, json={"name": "Checks"}, headers=csrf).json()
    url = f"{BASE}/{workflow['id']}/draft"
    for schedule, code in [
        ({"cron": "* * * * *", "timezone": "UTC"}, "schedule_too_often"),
        ({"cron": "not cron", "timezone": "UTC"}, "invalid_cron"),
        ({"cron": "0 8 * * *", "timezone": "Mars/Base"}, "invalid_timezone"),
    ]:
        problems = client.put(url, json={"graph": graph({"schedule": schedule})}, headers=csrf).json()["problems"]
        assert [(p["code"], p["setting"]) for p in problems] == [(code, "schedule")]


def test_a_due_schedule_starts_one_run_and_moves_to_the_next_time(client: TestClient) -> None:
    csrf, held = setup(client)
    schedule = {"cron": "0 8 * * *", "timezone": "Asia/Ho_Chi_Minh"}
    workflow_id = published(client, csrf, {"schedule": schedule})
    next_run = datetime.fromisoformat(client.get(f"{BASE}/{workflow_id}").json()["next_run_at"])
    assert next_run.astimezone(UTC).hour == 1  # 08:00 in UTC+7

    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    at_eight = replace(services.workflow_runs, clock=lambda: next_run + timedelta(seconds=30))
    assert at_eight.fire_schedules() == 1
    assert at_eight.fire_schedules() == 0  # already moved on
    moved = datetime.fromisoformat(client.get(f"{BASE}/{workflow_id}").json()["next_run_at"])
    assert moved - next_run == timedelta(days=1)
    runs = client.get(f"{BASE}/{workflow_id}/runs").json()
    assert [(r["trigger"], r["status"]) for r in runs] == [("schedule", "queued")]

    next_day = replace(services.workflow_runs, clock=lambda: moved + timedelta(seconds=30))
    assert next_day.fire_schedules() == 0  # the first run is still queued: skip if still running
    assert len(set(held.run_ids)) == 1  # a day later the waiting run is only sent to a worker again


def test_a_webhook_starts_a_run_with_its_body(client: TestClient) -> None:
    csrf, held = setup(client)
    workflow_id = published(client, csrf, {"webhook": True})
    path = client.get(f"{BASE}/{workflow_id}/webhook").json()["path"]

    started = client.post(path, json={"title": "Hello"})
    assert started.status_code == 202, started.text
    run = client.get(f"{BASE}/runs/{started.json()['run_id']}").json()
    assert (run["trigger"], run["start"]["body"]) == ("webhook", {"title": "Hello"})
    assert client.post(path, content=b"[1, 2]").json()["code"] == "invalid_body"

    rotated = client.post(f"{BASE}/{workflow_id}/webhook/rotate", headers=csrf).json()["path"]
    assert client.post(path, json={}).status_code == 404
    client.put(f"{BASE}/{workflow_id}/enabled", json={"enabled": False}, headers=csrf)
    assert client.post(rotated, json={}).status_code == 404
    assert client.post("/hooks/workflows/unknown", json={}).status_code == 404
    assert len(held.run_ids) == 1


def test_a_public_form_starts_one_run_per_submission(client: TestClient) -> None:
    csrf, held = setup(client)
    fields = {"type": "object", "properties": {"email": {"type": "string"}}, "required": ["email"]}
    workflow_id = published(client, csrf, {"form": {"title": "Contact us"}, "inputs": fields})
    token = client.get(f"{BASE}/{workflow_id}/form").json()["path"].removeprefix("/f/")
    path = f"/workflow-forms/{token}"
    assert client.get(path).json() == {"title": "Contact us", "description": "", "fields": fields}

    sent = {"values": {"email": "a@b.c"}, "submission_id": str(uuid4())}
    first, again = client.post(path, json=sent), client.post(path, json=sent)
    assert (first.status_code, again.json()) == (202, first.json()), first.text
    run = client.get(f"{BASE}/runs/{first.json()['run_id']}").json()
    assert (run["trigger"], run["start"]["inputs"]) == ("form", {"email": "a@b.c"})
    assert client.post(path, json={**sent, "submission_id": str(uuid4()), "values": {}}).json()["code"] == (
        "invalid_inputs"
    )
    # The form's secret opens nothing else.
    assert client.post(f"/hooks/workflows/{token}", json={}).status_code == 404

    client.post(f"{BASE}/{workflow_id}/form/rotate", headers=csrf)
    assert client.get(path).status_code == 404
    assert len(held.run_ids) == 1


def test_old_runs_are_deleted_after_the_retention_time(client: TestClient) -> None:
    csrf, _ = setup(client)
    workflow_id = published(client, csrf, {"webhook": True})
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    run_id = client.post(f"{BASE}/{workflow_id}/runs", json={}, headers=csrf).json()["run_id"]
    services.workflow_runs.advance(WorkflowRunId(run_id))
    assert client.get(f"{BASE}/runs/{run_id}").json()["status"] == "succeeded"

    later = replace(services.workflow_runs, clock=lambda: datetime.now(UTC) + timedelta(days=31))
    assert later.forget_old_runs() == 1
    assert client.get(f"{BASE}/runs/{run_id}").status_code == 404


def test_a_locked_workspace_starts_no_run(client: TestClient, session_factory: sessionmaker[Session]) -> None:
    csrf, _ = setup(client)
    workflow_id = published(client, csrf, {"webhook": True})
    path = client.get(f"{BASE}/{workflow_id}/webhook").json()["path"]
    with session_factory.begin() as session:
        session.execute(update(Workspace).values(locked_at=utcnow()))
        session.execute(update(Workflow).values(next_run_at=utcnow() - timedelta(minutes=1)))

    assert client.post(path, json={"title": "Hello"}).status_code == 404
    assert SqlWorkflowStore(session_factory).due(utcnow(), 10) == []
