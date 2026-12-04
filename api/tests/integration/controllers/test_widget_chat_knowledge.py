"""Chat with knowledge end to end: the app's knowledge bases are searched with the visitor's roles."""

from collections.abc import Iterator
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app import create_app
from configs import HarnessSettings
from extensions.application_services import ApplicationServices
from libs.caller import WorkspaceId
from models import Message
from services.knowledge.contracts import DocumentId, KnowledgeBaseId
from tests.integration.controllers.test_widget_chat import OWNER, ready_app, sse, use_scripted_model, widget_token

GUEST_TEXT = "Nhân viên được nghỉ phép mười hai ngày mỗi năm."
STAFF_TEXT = "Bảng lương nghỉ phép nội bộ chỉ dành cho nhân viên chính thức."


@pytest.fixture
def client(integration_settings: HarnessSettings, tmp_path: Path) -> Iterator[TestClient]:
    settings = integration_settings.model_copy(update={"STORAGE_FILES_ROOT": str(tmp_path / "files")})
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def sign_in(client: TestClient) -> dict[str, str]:
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def indexed_base(client: TestClient, csrf: dict[str, str], name: str, role_id: str, text: str) -> str:
    """A full-text knowledge base readable by one role, with one document indexed inline."""
    kb = client.post("/console/api/knowledge-bases", json={"name": name}, headers=csrf).json()
    client.put(f"/console/api/knowledge-bases/{kb['id']}/roles", json={"role_ids": [role_id]}, headers=csrf)
    files = {"file": (f"{name}.txt", text.encode())}
    doc = client.post(f"/console/api/knowledge-bases/{kb['id']}/documents", files=files, headers=csrf).json()
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    workspace = WorkspaceId(UUID(client.get("/console/api/me").json()["workspace_id"]))
    services.indexing.index(workspace, KnowledgeBaseId(UUID(kb["id"])), DocumentId(UUID(doc["id"])))
    return kb["id"]


def test_sources_come_only_from_bases_the_visitor_may_read(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    app = ready_app(client)
    csrf = sign_in(client)
    roles = {r["name"]: r["id"] for r in client.get(f"/console/api/apps/{app['id']}/roles").json()}
    staff = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": "staff"}, headers=csrf).json()
    public = indexed_base(client, csrf, "public", roles["guest"], GUEST_TEXT)
    internal = indexed_base(client, csrf, "internal", staff["id"], STAFF_TEXT)
    body = {"knowledge_base_ids": [public, internal], "retrieval": {"top_k": 4}}
    saved = client.put(f"/console/api/apps/{app['id']}/knowledge", json=body, headers=csrf)
    assert saved.status_code == 200
    assert saved.json()["knowledge_base_ids"] == [public, internal]
    client.cookies.clear()
    use_scripted_model(client, ["Mười hai ngày."])
    auth = widget_token(client, app)

    frames = sse(client.post("/widget/api/chat", json={"query": "nghỉ phép bao nhiêu ngày"}, headers=auth).text)

    events = [event for _, event, _ in frames]
    assert events[:3] == ["ping", "run_started", "retrieval"]
    assert events[-1] == "message_end"
    sources = frames[2][2]["sources"]
    assert [(s["position"], s["document_name"], s["knowledge_base_id"]) for s in sources] == [(1, "public.txt", public)]
    assert sources[0]["excerpt"] == GUEST_TEXT
    with session_factory() as session:
        stored = session.scalars(select(Message)).one()
    assert [s["content"] for s in stored.sources] == [GUEST_TEXT]
    assert stored.role_ids == [roles["guest"]]


def test_an_app_without_knowledge_sends_no_retrieval_event(client: TestClient) -> None:
    app = ready_app(client)
    use_scripted_model(client, ["Hi"])
    auth = widget_token(client, app)

    frames = sse(client.post("/widget/api/chat", json={"query": "Hi"}, headers=auth).text)

    assert "retrieval" not in [event for _, event, _ in frames]


def test_app_knowledge_refuses_bases_and_apps_it_cannot_see(client: TestClient) -> None:
    app = ready_app(client)
    csrf = sign_in(client)
    url = f"/console/api/apps/{app['id']}/knowledge"

    assert client.get(url).json() == {
        "knowledge_base_ids": [],
        "retrieval": {"top_k": 4, "score_threshold": None, "rerank_enabled": False, "show_sources": True},
    }
    missing = client.put(url, json={"knowledge_base_ids": [str(UUID(int=1))]}, headers=csrf)
    assert missing.status_code == 404
    rerank = client.put(url, json={"retrieval": {"rerank_enabled": True}}, headers=csrf)
    assert rerank.status_code == 422
    other_app = f"/console/api/apps/{UUID(int=2)}/knowledge"
    assert client.put(other_app, json={}, headers=csrf).status_code == 404


def test_the_run_state_returns_sources_unless_the_app_hides_them(client: TestClient) -> None:
    app = ready_app(client)
    csrf = sign_in(client)
    roles = {r["name"]: r["id"] for r in client.get(f"/console/api/apps/{app['id']}/roles").json()}
    public = indexed_base(client, csrf, "public", roles["guest"], GUEST_TEXT)
    url = f"/console/api/apps/{app['id']}/knowledge"
    client.put(url, json={"knowledge_base_ids": [public]}, headers=csrf)
    use_scripted_model(client, ["Mười hai ngày."])
    auth = widget_token(client, app)

    frames = sse(client.post("/widget/api/chat", json={"query": "nghỉ phép bao nhiêu ngày"}, headers=auth).text)
    run_id = frames[1][2]["run_id"]
    state = client.get(f"/widget/api/runs/{run_id}", headers=auth).json()
    assert [(s["position"], s["document_name"], s["excerpt"]) for s in state["sources"]] == [
        (1, "public.txt", GUEST_TEXT)
    ]

    client.put(url, json={"knowledge_base_ids": [public], "retrieval": {"show_sources": False}}, headers=csrf)
    assert client.get(f"/widget/api/runs/{run_id}", headers=auth).json()["sources"] == []
