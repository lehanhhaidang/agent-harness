"""External knowledge end to end: connections, an external knowledge base, retrieval tests, and chat.

The external service is a fake on a mock transport, so the contract is checked without a network.
"""

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from adapters.external_knowledge.http_gateway import HttpExternalGateway
from app import create_app
from configs import HarnessSettings
from extensions.application_services import ApplicationServices
from tests.integration.controllers.test_widget_chat import (
    OWNER,
    InlineQueue,
    ready_app,
    sse,
    use_scripted_model,
    widget_token,
)
from tests.unit.adapters.test_external_gateway import MockOutbound

RECORDS = [{"content": "Nghỉ phép 12 ngày mỗi năm.", "score": 0.8, "title": "HR policy"}]


@pytest.fixture
def client(integration_settings: HarnessSettings, tmp_path: Path) -> Iterator[TestClient]:
    settings = integration_settings.model_copy(update={"STORAGE_FILES_ROOT": str(tmp_path / "files")})
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def fake_service(client: TestClient) -> MockOutbound:
    """Route every external call of the app to a fake service that answers `RECORDS`."""
    outbound = MockOutbound(lambda _: httpx.Response(200, json={"records": RECORDS}))
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    external = replace(services.external_knowledge, gateway=HttpExternalGateway(outbound))
    retrieval = replace(services.retrieval, external=external)
    chat_runs = replace(services.chat_runs, knowledge=retrieval)
    client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
        services,
        external_knowledge=external,
        retrieval=retrieval,
        chat_runs=chat_runs,
        chat=replace(services.chat, queue=InlineQueue(chat_runs)),
    )
    return outbound


def sign_in(client: TestClient) -> dict[str, str]:
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def connection_body(**overrides: object) -> dict:
    return {"name": "HR service", "endpoint": "https://kb.example.com/api", "api_key": "sk-secret-123456"} | overrides


def test_an_external_base_is_searched_for_readers_only_and_cited_in_chat(
    client: TestClient, fake_service: MockOutbound
) -> None:
    app = ready_app(client)
    use_scripted_model(client, ["Mười hai ngày."])
    csrf = sign_in(client)

    created = client.post("/console/api/external-knowledge-apis", json=connection_body(), headers=csrf)
    assert created.status_code == 201
    api = created.json()
    assert api["api_key"] != "sk-secret-123456"
    assert api["identity_mode"] == "id_and_roles"
    probe = json.loads(fake_service.requests[-1].content)
    assert probe["query"] == ""
    assert fake_service.requests[-1].headers["Authorization"] == "Bearer sk-secret-123456"

    body = {"name": "HR external", "external": {"api_id": api["id"], "knowledge_id": "hr-docs"}}
    kb = client.post("/console/api/knowledge-bases", json=body, headers=csrf).json()
    assert (kb["search_mode"], kb["external"]["knowledge_id"]) == ("external", "hr-docs")
    roles = {r["name"]: r["id"] for r in client.get(f"/console/api/apps/{app['id']}/roles").json()}
    staff = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": "staff"}, headers=csrf).json()
    client.put(f"/console/api/knowledge-bases/{kb['id']}/roles", json={"role_ids": [roles["guest"]]}, headers=csrf)

    upload = client.post(
        f"/console/api/knowledge-bases/{kb['id']}/documents", files={"file": ("a.txt", b"x")}, headers=csrf
    )
    assert (upload.status_code, upload.json()["code"]) == (409, "external_knowledge_base")
    in_use = client.delete(f"/console/api/external-knowledge-apis/{api['id']}", headers=csrf)
    assert (in_use.status_code, in_use.json()["code"]) == (409, "external_api_in_use")

    test_url = f"/console/api/knowledge-bases/{kb['id']}/retrieval-test"
    calls = len(fake_service.requests)
    hidden = client.post(test_url, json={"query": "nghỉ phép", "role_ids": [staff["id"]]}, headers=csrf).json()
    assert hidden["chunks"] == []
    assert len(fake_service.requests) == calls
    found = client.post(test_url, json={"query": "nghỉ phép", "role_ids": [roles["guest"]]}, headers=csrf).json()
    assert [(c["document_name"], c["document_id"], c["score"]) for c in found["chunks"]] == [("HR policy", None, 0.8)]

    client.put(f"/console/api/apps/{app['id']}/knowledge", json={"knowledge_base_ids": [kb["id"]]}, headers=csrf)
    client.cookies.clear()
    frames = sse(client.post("/widget/api/chat", json={"query": "nghỉ phép"}, headers=widget_token(client, app)).text)

    retrieval = next(data for _, event, data in frames if event == "retrieval")
    assert [(s["document_name"], s["document_id"], s["segment_id"]) for s in retrieval["sources"]] == [
        ("HR policy", None, None)
    ]
    sent = json.loads(fake_service.requests[-1].content)
    assert (sent["knowledge_id"], sent["query"]) == ("hr-docs", "nghỉ phép")
    assert sent["user"] == {"id": None, "anonymous": True, "roles": ["guest"]}


def test_connections_are_validated_masked_and_editable(client: TestClient, fake_service: MockOutbound) -> None:
    ready_app(client)
    csrf = sign_in(client)
    url = "/console/api/external-knowledge-apis"

    bad = client.post(url, json=connection_body(endpoint="ftp://kb.example.com"), headers=csrf)
    assert (bad.status_code, bad.json()["code"]) == (422, "invalid_external_api")
    api = client.post(url, json=connection_body(), headers=csrf).json()
    taken = client.post(url, json=connection_body(), headers=csrf)
    assert taken.status_code == 409

    edited = client.put(
        f"{url}/{api['id']}", json=connection_body(api_key=api["api_key"], identity_mode="none"), headers=csrf
    )
    assert edited.json()["identity_mode"] == "none"
    assert fake_service.requests[-1].headers["Authorization"] == "Bearer sk-secret-123456"

    fake_service.handler = lambda _: httpx.Response(401, json={})
    refused = client.post(url, json=connection_body(name="Other"), headers=csrf)
    assert (refused.status_code, refused.json()["code"]) == (422, "external_call_failed")

    assert client.delete(f"{url}/{api['id']}", headers=csrf).status_code == 204
    assert client.get(url).json() == []
