"""The public page that answers what a workflow asked by mail (spec W11-08): real PostgreSQL and Redis."""

from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from extensions.application_services import ApplicationServices
from libs.clock import utcnow
from services.workflows.run_contracts import ASKS_BY_MAIL, NewRequest, WorkflowRunId
from tests.integration.controllers.test_workflow_triggers import BASE, Held, published, setup

PERSON = {"User-Agent": "Mozilla/5.0"}
FORM = {"type": "object", "properties": {"day": {"type": "string"}}, "required": ["day"]}


class Asker:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.csrf, self.held = setup(client)
        workflow = published(client, self.csrf, {"webhook": True})
        started = client.post(f"{BASE}/{workflow}/runs", json={"inputs": {}}, headers=self.csrf)
        assert started.status_code in {200, 201, 202}, started.text
        self.run_id = WorkflowRunId(self.held.run_ids[0])
        services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
        self.services = services
        self.workspace = services.workflow_runs.runs.load(self.run_id).workspace_id  # pyrefly: ignore

    def ask(self, **details: Any) -> tuple[UUID, str]:
        new = NewRequest(
            uuid4(), self.run_id, "ask", ASKS_BY_MAIL, "Ok?", details, expires_at=utcnow() + timedelta(hours=1)
        )
        self.services.workflow_requests.inbox.create(self.workspace, new)  # pyrefly: ignore[missing-attribute]
        token = self.services.workflow_answers._token(new.id)
        return new.id, f"/workflow-answers/{token}"

    def answer(self, request_id: UUID) -> Any:
        return self.services.workflow_requests.inbox.state(request_id)  # pyrefly: ignore[missing-attribute]


def test_an_approval_counts_once(client: TestClient) -> None:
    asker = Asker(client)
    request_id, path = asker.ask(answer_type="approval", approval="double", title="Post it?")
    page = client.get(path).json()
    assert (page["answer_type"], page["title"], page["text"]) == ("approval", "Post it?", "Ok?")
    assert client.get("/console/api/workflow-requests").json() == []

    for agent in ("", "Googlebot/2.1", "SkypeUriPreview"):
        assert client.post(path, json={"approved": True}, headers={"User-Agent": agent}).status_code == 404
    assert client.post(path, json={}, headers=PERSON).status_code == 422
    assert client.post(path, json={"approved": False}, headers=PERSON).status_code == 204
    found = asker.answer(request_id)
    assert (found.status, found.answer["approved"], found.decided_by) == ("answered", False, "mail")
    assert client.post(path, json={"approved": True}, headers=PERSON).status_code == 409
    assert client.get(path).status_code == 409


def test_text_and_forms_are_checked(client: TestClient) -> None:
    asker = Asker(client)
    request_id, path = asker.ask(answer_type="text", css="h1{}", submit_label="Go")
    assert (client.get(path).json()["css"], client.get(path).json()["submit_label"]) == ("h1{}", "Go")
    assert client.post(path, json={"values": {"text": " "}}, headers=PERSON).status_code == 422
    assert client.post(path, json={"values": {"text": "Xin chào"}}, headers=PERSON).status_code == 204
    assert asker.answer(request_id).answer["text"] == "Xin chào"

    request_id, path = asker.ask(answer_type="form", form=FORM)
    assert client.get(path).json()["form"] == FORM
    assert client.post(path, json={"values": {}}, headers=PERSON).status_code == 422
    assert client.post(path, json={"values": {"day": "Mon"}}, headers=PERSON).status_code == 204
    assert asker.answer(request_id).answer["form"] == {"day": "Mon"}

    single = asker.ask(answer_type="approval", approval="single")[1]
    assert client.post(single, json={"approved": False}, headers=PERSON).status_code == 422


def test_a_link_opens_only_its_own_open_question(client: TestClient) -> None:
    asker = Asker(client)
    _, path = asker.ask(answer_type="approval", approval="single")
    for wrong in (f"{path[:-2]}AA", f"{path}x", "/workflow-answers/x", "/workflow-answers/%C3%A9"):
        assert client.get(wrong).status_code == 404
    client.post(f"{BASE}/runs/{asker.run_id}/stop", headers=asker.csrf)
    assert client.get(path).status_code == 404
    assert client.post(path, json={"approved": True}, headers=PERSON).status_code == 404
    assert isinstance(asker.held, Held)
