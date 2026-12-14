"""P2 acceptance (spec P2-09): one app served through every surface at once.

An app has roles `staff` and `guest`, each reading its own knowledge base. It is reached through a widget
(anonymous visitors and host-signed users), the Admin UI console, a public and a private standalone page, and the
headless API (a fixed-roles key in blocking and streaming modes, and a verified-user key). Runs execute inline
with a scripted model that records the prompt it saw, so the checks cover what the model saw and what each caller
got: permissions, identity per surface, rate limits per deployment, and the two API modes. The n8n example
workflow is checked against the API's request schema.
"""

import json
import re
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from jwt.algorithms import ECAlgorithm

from app import create_app
from configs import HarnessSettings
from controllers.v1.chat import ChatMessageRequest
from extensions.application_services import ApplicationServices
from tests.fakes.chat import ScriptedRunner
from tests.fakes.host_identity import AUDIENCE, ISSUER, KEY_ID, HostIdentity, running_host
from tests.integration.acceptance.test_p1_acceptance import OWNER, Console
from tests.integration.controllers.test_widget_chat import InlineQueue, sse

STAFF_TEXT = "Nhân viên chính thức được nghỉ phép 15 ngày mỗi năm."
GUEST_TEXT = "Cửa hàng mở cửa từ 8 giờ sáng đến 9 giờ tối mỗi ngày."
QUESTION = "nghỉ phép bao nhiêu ngày và cửa hàng mở cửa lúc mấy giờ"
HOST_ORIGIN = "https://intranet.example"
MEMBER = {"email": "staff@example.com", "name": "Staff", "password": "staff-password", "role": "member"}
SESSION_ID = "visitor-5f0e2c7a-4b1d-4e8a-9c3f-2d6b8a1e"
WORKFLOW = Path(__file__).resolve().parents[4] / "docs" / "examples" / "n8n-telegram" / "workflow.json"


@pytest.fixture(scope="module")
def host() -> Iterator[HostIdentity]:
    with running_host() as identity:
        yield identity


@pytest.fixture
def client(integration_settings: HarnessSettings, tmp_path: Path) -> Iterator[TestClient]:
    settings = integration_settings.model_copy(update={"STORAGE_FILES_ROOT": str(tmp_path / "files")})
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def model(client: TestClient) -> ScriptedRunner:
    runner = ScriptedRunner(chunks=["Đây là câu trả lời."])
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    worker = replace(services.chat_runs, model=runner)
    client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
        services, chat_runs=worker, chat=replace(services.chat, queue=InlineQueue(worker))
    )
    return runner


class World:
    """The app, its roles and deployments, and the keys callers use."""

    def __init__(self, client: TestClient, host: HostIdentity) -> None:
        self.client = client
        console = Console(client)
        self.console = console
        console.call("PUT", "/providers/openai/credentials", json={"values": {"api_key": "sk-test-000000"}})
        console.call("POST", "/members", json=MEMBER)
        model = {"provider": "openai", "model": "gpt-test"}
        self.app = console.call("POST", "/apps", json={"name": "Company", "model": model})
        app_id = self.app["id"]
        self.roles: dict[str, str] = {}
        for name in ("staff", "guest"):
            role = console.call("POST", f"/apps/{app_id}/roles", json={"name": name})
            console.call("PUT", f"/apps/roles/{role['id']}/prompt/draft", json={"content": "You answer questions."})
            console.call("POST", f"/apps/roles/{role['id']}/prompt/publish")
            self.roles[name] = role["id"]
        bases = [
            console.base("staff-handbook", self.roles["staff"], STAFF_TEXT),
            console.base("store-faq", self.roles["guest"], GUEST_TEXT),
        ]
        console.call("PUT", f"/apps/{app_id}/knowledge", json={"knowledge_base_ids": bases})

        deployments = console.call("GET", f"/apps/{app_id}/deployments")
        self.widget = next(d for d in deployments if d["kind"] == "widget")
        self.widget = self.patch(
            self.widget,
            allowed_origins=[HOST_ORIGIN],
            anonymous_enabled=True,
            anonymous_role_id=self.roles["guest"],
            jwks_url=host.jwks_url,
            jwt_issuer=ISSUER,
            jwt_audience=AUDIENCE,
            enabled=True,
        )
        console.call(
            "PUT",
            f"/apps/{app_id}/deployments/console",
            json={"enabled": True, "owner_role_id": self.roles["staff"]},
        )
        self.public_page = self.patch(
            self.create("standalone", "Store help"),
            enabled=True,
            access_mode="public",
            anonymous_role_id=self.roles["guest"],
        )
        self.private_page = self.patch(
            self.create("standalone", "Staff help"),
            enabled=True,
            access_mode="private",
            member_role_id=self.roles["staff"],
        )
        api = console.call("PUT", f"/apps/{app_id}/deployments/api", json={"enabled": True, "name": "n8n"})
        self.fixed_key = console.call(
            "POST",
            f"/deployments/{api['id']}/api-keys",
            json={"name": "Telegram", "identity_mode": "fixed_roles", "role_ids": [self.roles["guest"]]},
        )["secret"]
        portal = self.patch(self.create("api", "Portal"), enabled=True)
        public_jwk = json.loads(ECAlgorithm.to_jwk(host.private_key.public_key())) | {"kid": KEY_ID}
        console.call(
            "POST", f"/deployments/{portal['id']}/signing-keys", json={"label": "Portal", "public_jwk": public_jwk}
        )
        self.verified_key = console.call(
            "POST",
            f"/deployments/{portal['id']}/api-keys",
            json={"name": "Portal backend", "identity_mode": "verified_user"},
        )["secret"]

    def create(self, kind: str, name: str) -> dict:
        return self.console.call("POST", f"/apps/{self.app['id']}/deployments", json={"kind": kind, "name": name})

    def patch(self, deployment: dict, **fields: Any) -> dict:
        return self.console.call("PATCH", f"/deployments/{deployment['id']}", json=fields)

    def sign_in(self, email: str, password: str) -> dict[str, str]:
        self.client.cookies.clear()
        self.client.post("/console/api/login", json={"email": email, "password": password})
        return {"X-CSRF-Token": self.client.cookies["csrf_token"]}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def widget_chat(client: TestClient, token: str, query: str = QUESTION) -> dict:
    response = client.post("/widget/api/chat", json={"query": query}, headers=bearer(token))
    assert response.status_code == 200, response.text
    events = {event: data for _, event, data in sse(response.text)}
    assert "message_end" in events, events
    return {"documents": sorted(s["document_name"] for s in events["retrieval"]["sources"]), "token": token}


def callers(world: World, host: HostIdentity) -> dict[str, dict]:
    """Every surface asks the same question once; returns the documents each one was given."""
    client = world.client
    results: dict[str, dict] = {}

    anonymous = client.post(
        "/widget/api/session/anonymous",
        json={
            "app_code": world.widget["code"],
            "site_key": world.widget["site_key"],
            "session_id": SESSION_ID,
            "origin": HOST_ORIGIN,
        },
    )
    results["widget anonymous"] = widget_chat(client, anonymous.json()["token"])
    host_session = client.post(
        "/widget/api/session",
        json={"app_code": world.widget["code"], "host_token": host.sign({"sub": "u-1", "roles": ["staff"]})},
    )
    results["widget signed in"] = widget_chat(client, host_session.json()["token"])

    csrf = world.sign_in(OWNER["email"], OWNER["password"])
    console = client.post("/console/api/deployments/console/session", headers=csrf)
    results["console"] = widget_chat(client, console.json()["token"])

    public = client.post(f"/widget/api/standalone/{world.public_page['code']}/session", json={"session_id": SESSION_ID})
    results["public page"] = widget_chat(client, public.json()["token"])
    csrf = world.sign_in(MEMBER["email"], MEMBER["password"])
    private = client.post(f"/console/api/deployments/standalone/{world.private_page['code']}/session", headers=csrf)
    assert private.status_code == 200, private.text
    results["private page"] = widget_chat(client, private.json()["token"])
    client.cookies.clear()

    blocking = client.post(
        "/v1/chat/messages",
        json={"query": QUESTION, "external_user_id": "tg-1", "conversation_id": "latest"},
        headers=bearer(world.fixed_key),
    )
    assert blocking.status_code == 200, blocking.text
    results["api blocking"] = {
        "documents": sorted(s["document_name"] for s in blocking.json()["sources"]),
        "answer": blocking.json()["answer"],
    }
    streaming = client.post(
        "/v1/chat/messages",
        json={"query": QUESTION, "external_user_id": "tg-1", "response_mode": "streaming"},
        headers=bearer(world.fixed_key),
    )
    events = sse(streaming.text)
    results["api streaming"] = {
        "documents": sorted(s["document_name"] for _, e, d in events if e == "retrieval" for s in d["sources"]),
        "answer": "".join(d["text"] for _, e, d in events if e == "text_delta"),
    }
    user_token = host.sign({"sub": "u-1", "roles": ["staff"]})
    verified = client.post(
        "/v1/chat/messages",
        json={"query": QUESTION},
        headers={**bearer(world.verified_key), "X-Harness-User-Token": user_token},
    )
    assert verified.status_code == 200, verified.text
    results["api verified user"] = {"documents": sorted(s["document_name"] for s in verified.json()["sources"])}
    return results


def test_every_surface_keeps_its_permissions_identity_and_limits(
    client: TestClient, host: HostIdentity, model: ScriptedRunner
) -> None:
    world = World(client, host)

    results = callers(world, host)

    # Permissions: each caller gets only its role's document, and the model saw only that.
    staff = ["staff-handbook.txt"]
    guest = ["store-faq.txt"]
    expected = {
        "widget anonymous": guest,
        "widget signed in": staff,
        "console": staff,
        "public page": guest,
        "private page": staff,
        "api blocking": guest,
        "api streaming": guest,
        "api verified user": staff,
    }
    assert {name: result["documents"] for name, result in results.items()} == expected
    prompts = [request.system_prompt for request in model.requests]
    assert len(prompts) == len(expected)
    for prompt, documents in zip(prompts, expected.values(), strict=True):
        assert (STAFF_TEXT in prompt, GUEST_TEXT in prompt) == (documents == staff, documents == guest)

    # The API's two modes give the same answer and sources.
    assert results["api blocking"] == results["api streaming"]

    # Identity: the same host user on the widget and on the API is two end users with separate histories.
    widget_conversations = client.get("/widget/api/conversations", headers=bearer(results["widget signed in"]["token"]))
    assert len(widget_conversations.json()) == 1
    user_token = host.sign({"sub": "u-1", "roles": ["staff"]})
    api_conversations = client.get(
        "/v1/conversations", headers={**bearer(world.verified_key), "X-Harness-User-Token": user_token}
    )
    assert len(api_conversations.json()) == 1
    assert widget_conversations.json()[0]["id"] != api_conversations.json()[0]["id"]

    # Rate limits are per deployment: a limit of 1 per user on the public page refuses its second message only.
    world.sign_in(OWNER["email"], OWNER["password"])
    world.console.csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}
    world.console.call(
        "PUT", f"/deployments/{world.public_page['id']}/rate-limits", json={"messages_per_end_user_per_minute": 1}
    )
    client.cookies.clear()
    again = client.post("/widget/api/chat", json={"query": QUESTION}, headers=bearer(results["public page"]["token"]))
    assert (again.status_code, again.json()["code"]) == (429, "rate_limited")
    widget_chat(client, results["widget anonymous"]["token"])


def test_the_n8n_example_sends_a_valid_request_and_holds_no_secret() -> None:
    raw = WORKFLOW.read_text(encoding="utf-8")
    workflow = json.loads(raw)

    nodes = {node["name"]: node for node in workflow["nodes"]}
    assert {node["type"] for node in nodes.values()} == {
        "n8n-nodes-base.telegramTrigger",
        "n8n-nodes-base.httpRequest",
        "n8n-nodes-base.telegram",
    }
    request = nodes["Ask Agent Harness"]["parameters"]
    assert (request["method"], request["url"].endswith("/v1/chat/messages")) == ("POST", True)
    assert request["genericAuthType"] == "httpHeaderAuth"
    assert request["options"]["timeout"] > 120_000

    body = request["jsonBody"].removeprefix("=")
    body = body.replace("{{ JSON.stringify($json.message.text) }}", json.dumps("How many leave days?"))
    body = body.replace("{{ $json.message.chat.id }}", "123456789")
    parsed = ChatMessageRequest.model_validate(json.loads(body))
    assert (parsed.external_user_id, parsed.conversation_id, parsed.response_mode) == (
        "tg-123456789",
        "latest",
        "blocking",
    )
    assert workflow["connections"]["Telegram Trigger"]["main"][0][0]["node"] == "Ask Agent Harness"
    assert workflow["connections"]["Ask Agent Harness"]["main"][0][0]["node"] == "Reply"

    assert "harness_sk_" not in raw
    assert all("credentials" not in node for node in workflow["nodes"])
    assert not re.search(r"\d{8,10}:[A-Za-z0-9_-]{35}", raw)
