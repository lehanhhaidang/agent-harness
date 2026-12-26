"""P1 acceptance: an agent's users never retrieve another agent's documents, and answers cite their sources.

Since spec AC-00 audiences are separated by agent: the intranet agent reads the HR handbook, and the sales plan
belongs to another agent. Users sign in through host-signed JWTs. Everything runs end to end (admission,
retrieval inside the SQL query, the system prompt, the SSE stream, the stored message) with a scripted model that
records the prompt it was given, so the test checks what the model saw as well as what the user saw.
"""

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app import create_app
from configs import DawkeepSettings
from extensions.application_services import ApplicationServices
from libs.caller import WorkspaceId
from models import Message
from services.knowledge.contracts import DocumentId, KnowledgeBaseId
from tests.fakes.chat import CITE_ALL, ScriptedRunner
from tests.fakes.host_identity import AUDIENCE, ISSUER, HostIdentity, let_app_reach, running_host
from tests.integration.controllers.test_widget_chat import InlineQueue, sse

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "Owner-password1"}
HR_TEXT = "Nhân viên chính thức được nghỉ phép 15 ngày mỗi năm. 正式员工每年有十五天年假。"
SALES_TEXT = "Hoa hồng bán hàng quý này là 7 phần trăm doanh thu. 本季度销售佣金为收入的百分之七。"


@pytest.fixture(scope="module")
def host() -> Iterator[HostIdentity]:
    with running_host() as identity:
        yield identity


@pytest.fixture
def client(integration_settings: DawkeepSettings, tmp_path: Path) -> Iterator[TestClient]:
    settings = integration_settings.model_copy(update={"STORAGE_FILES_ROOT": str(tmp_path / "files")})
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def model(client: TestClient) -> ScriptedRunner:
    """Answers with fixed text and records every request, run inline instead of in a worker."""
    runner = ScriptedRunner(chunks=[f"Đây là câu trả lời {CITE_ALL}."])
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    worker = replace(services.chat_runs, model=runner)
    client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
        services, chat_runs=worker, chat=replace(services.chat, queue=InlineQueue(worker))
    )
    return runner


class Console:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        client.post("/console/api/setup", json=OWNER)
        client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
        self.csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}
        self.workspace = WorkspaceId(UUID(client.get("/console/api/me").json()["workspace_id"]))

    def call(self, method: str, path: str, **kwargs: Any) -> dict:
        response = self.client.request(method, f"/console/api{path}", headers=self.csrf, **kwargs)
        assert response.status_code < 300, response.text
        return response.json() if response.content else {}

    def base(self, name: str, text: str) -> str:
        """A keyword-searched knowledge base with one document indexed inline."""
        kb = self.call("POST", "/knowledge-bases", json={"name": name})
        doc = self.call(
            "POST", f"/knowledge-bases/{kb['id']}/documents", files={"file": (f"{name}.txt", text.encode())}
        )
        services: ApplicationServices = self.client.app.state.services  # pyrefly: ignore[missing-attribute]
        services.indexing.index(self.workspace, KnowledgeBaseId(UUID(kb["id"])), DocumentId(UUID(doc["id"])))
        return kb["id"]


def acceptance_app(client: TestClient, host: HostIdentity) -> dict:
    """The intranet agent, reading the HR handbook; the sales plan belongs to the sales agent."""
    let_app_reach(client, host)
    console = Console(client)
    console.call("PUT", "/providers/openai/credentials", json={"values": {"api_key": "sk-test-000000"}})
    model = {"provider": "openai", "model": "gpt-test"}
    app = console.call("POST", "/apps", json={"name": "Intranet", "model": model})
    sales = console.call("POST", "/apps", json={"name": "Sales", "model": model})
    for agent in (app, sales):
        console.call("PUT", f"/apps/{agent['id']}/prompt/draft", json={"content": "You answer staff questions."})
        console.call("POST", f"/apps/{agent['id']}/prompt/publish")
    settings = {"name": "Intranet", "model": {"provider": "openai", "model": "gpt-test"}}
    app = console.call("PUT", f"/apps/{app['id']}", json=settings)
    widget = console.call("POST", f"/apps/{app['id']}/deployments", json={"kind": "widget", "name": "Intranet"})
    sign_in = {
        "enabled": True,
        "jwt_issuer": ISSUER,
        "jwt_audience": AUDIENCE,
        "jwks_url": host.jwks_url,
        "allowed_origins": ["https://intranet.example"],
    }
    widget = console.call("PATCH", f"/deployments/{widget['id']}", json=sign_in)
    app = app | {"app_code": widget["code"]}
    console.call(
        "PUT", f"/apps/{app['id']}/knowledge", json={"knowledge_base_ids": [console.base("hr-handbook", HR_TEXT)]}
    )
    sales_plan = console.base("sales-plan", SALES_TEXT)
    console.call("PUT", f"/apps/{sales['id']}/knowledge", json={"knowledge_base_ids": [sales_plan]})
    client.cookies.clear()
    return app


def ask(client: TestClient, host: HostIdentity, app: dict, user: str, query: str) -> dict:
    """Sign `user` in through the host, ask once, and return the retrieval event and the answer."""
    host_token = host.sign({"sub": user, "name": user})
    session = client.post("/widget/api/session", json={"app_code": app["app_code"], "host_token": host_token})
    assert session.status_code == 200, session.text
    auth = {"Authorization": f"Bearer {session.json()['token']}"}
    frames = sse(client.post("/widget/api/chat", json={"query": query}, headers=auth).text)
    events = {event: data for _, event, data in frames}
    assert "message_end" in events, frames
    return {"sources": events.get("retrieval", {"sources": []})["sources"], "run_id": events["run_started"]["run_id"]}


def test_users_never_retrieve_another_agents_documents_and_answers_cite_their_own(
    client: TestClient, host: HostIdentity, model: ScriptedRunner, session_factory: sessionmaker[Session]
) -> None:
    app = acceptance_app(client, host)

    # Users ask about the sales agent's document, using its own words: nothing comes back.
    an_asks_sales = ask(client, host, app, "an", "hoa hồng bán hàng quý này")
    binh_asks_sales = ask(client, host, app, "binh", "销售佣金")
    assert an_asks_sales["sources"] == []
    assert binh_asks_sales["sources"] == []

    # Asking about the agent's own document: the answer cites it.
    an_asks_hr = ask(client, host, app, "an", "nghỉ phép bao nhiêu ngày")
    assert [(s["position"], s["document_name"]) for s in an_asks_hr["sources"]] == [(1, "hr-handbook.txt")]

    # The model never saw the other agent's document.
    prompts = [request.system_prompt for request in model.requests]
    assert len(prompts) == 3
    assert all(SALES_TEXT not in p for p in prompts)
    assert HR_TEXT in prompts[2]

    # The stored messages keep the same sources.
    with session_factory() as session:
        stored = {str(m.id): m.sources for m in session.scalars(select(Message))}
    assert stored[an_asks_sales["run_id"]] == []
    assert stored[binh_asks_sales["run_id"]] == []
    assert [s["content"] for s in stored[an_asks_hr["run_id"]]] == [HR_TEXT]
