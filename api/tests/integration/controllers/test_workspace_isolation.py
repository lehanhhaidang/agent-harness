"""Nobody reaches another workspace (spec P6-02, item 6).

The owner of a second workspace calls every console route that takes an id, with ids of the first workspace. Each
call must be refused, and the first workspace must read the same afterwards. A new route with an id fails the suite
until its id is seeded here.
"""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from jwt.algorithms import ECAlgorithm
from sqlalchemy.orm import Session, sessionmaker

from app import create_app
from configs import DawkeepSettings
from enums.approvals import ApprovalDecision
from enums.deployments import DeploymentKind
from enums.mcp import McpAuthKind, McpGrant, McpServerStatus
from enums.tool_policy import ToolApprover
from enums.workflows import NodeRunStatus, RunTrigger, WorkflowRunStatus
from extensions.application_services import ApplicationServices
from libs.caller import WorkspaceId
from models import (
    App,
    ApprovalRequest,
    ChannelConnection,
    Conversation,
    Deployment,
    EndUser,
    ExternalKnowledgeApi,
    McpServer,
    Message,
    Segment,
    TypeBase,
    WorkflowClaim,
    WorkflowMark,
    WorkflowNodeRun,
    WorkflowRequest,
    WorkflowRun,
)
from repositories.workflows.chat_repository import CHAT_NODE
from services.mcp.contracts import McpConnection, McpOAuth, McpServerId
from services.workflows.chats import MANAGED_WORKFLOW_CHAT
from tests.integration.controllers.test_console_tool_imports import import_body, shop

API = "/console/api"
OWNER = {"workspace_name": "First", "email": "owner@example.com", "name": "Owner", "password": "Owner-password1"}
VISITOR = {
    "workspace_name": "Second",
    "email": "visitor@example.com",
    "name": "Visitor",
    "password": "Visitor-password1",
}
HTTP_TOOL = {"name": "stock", "description": "Stock", "url": "https://api.shop.example.com/stock"}
EXTERNAL = {"name": "Wiki", "endpoint": "https://wiki.example.com", "api_key": "wiki-key-0123456789"}
LLM_URL = "https://llm.example.com/v1"
JWK = {"kty": "EC", "crv": "P-256", "x": "A" * 43, "y": "A" * 43, "kid": "k1"}

CODE_LENGTH = 12
"""Shorter values, such as a version or a node key, are not unique to a workspace."""
NOT_IDS = {"provider", "plugin", "model", "tool"}
"""Path values that name a provider, a model or a tool instead of a stored row."""


def test_no_route_reaches_another_workspace(two: "Two") -> None:
    before = two.read_first()
    assert not [f"{status} {path}" for path, (status, _) in before.items() if status != 200]

    reached = []
    for method, path in two.routes():
        route = f"{method} {path.removeprefix(API)}"
        sent: dict[str, Any] = {"files": FILE} if route in UPLOADS else {"json": BODIES.get(route, {})}
        response = two.second.request(method, two.filled(path), headers=two.second_csrf, **sent)
        status, text = TELLS_NOTHING.get(route, (404, ""))
        if response.status_code != status or text not in response.text:
            reached.append(f"{route}: {response.status_code} {response.text[:200]}")

    assert not reached, "\n".join(reached)
    after = two.read_first()
    changed = [f"{path}:\n  {before[path]}\n  {after[path]}" for path in before if before[path] != after[path]]
    assert not changed, "\n".join(changed)


def test_lists_show_only_the_callers_workspace(two: "Two") -> None:
    leaked = []
    for method, path in two.all_routes():
        if method != "GET" or "{" in path:
            continue
        text = two.second.get(path).text
        leaked += [f"{path}: {name}" for name, value in two.ids.items() if len(value) >= CODE_LENGTH and value in text]
    assert not leaked, "\n".join(leaked)


def test_only_the_operator_reaches_the_system_area(two: "Two") -> None:
    system = [(m, path) for m, path in two.all_routes() if path.startswith(f"{API}/system/")]
    assert system
    for method, path in system:
        response = two.second.request(method, two.filled(path), headers=two.second_csrf, json={})
        assert (response.status_code, response.json()["code"]) == (404, "not_found"), path


@dataclass
class Two:
    first: TestClient
    second: TestClient
    first_csrf: dict[str, str]
    second_csrf: dict[str, str]
    ids: dict[str, str]
    """Path parameter to its value in the first workspace; `<segment before it>/<parameter>` where names repeat."""

    def all_routes(self) -> list[tuple[str, str]]:
        """Every method and path of the console API, as its schema lists them."""
        paths = self.first.app.openapi()["paths"]  # pyrefly: ignore[missing-attribute]
        methods = {"get", "post", "put", "patch", "delete"}
        found = [
            (m.upper(), path) for path, item in paths.items() if path.startswith(API) for m in item if m in methods
        ]
        assert found, "The schema lists no console route."
        return found

    def routes(self) -> list[tuple[str, str]]:
        """Every method and path that takes an id."""
        found = [(m, path) for m, path in self.all_routes() if set(re.findall(r"{(\w+)}", path)) - NOT_IDS]
        assert found, "No route takes an id."
        return found

    def filled(self, path: str) -> str:
        parts = path.split("/")
        for at, part in enumerate(parts):
            if part.startswith("{"):
                name = part.strip("{}")
                parts[at] = self.ids.get(f"{parts[at - 1]}/{name}") or self.ids[name]
        return "/".join(parts)

    def read_first(self) -> dict[str, tuple[int, str]]:
        return {
            path: (response.status_code, response.text)
            for method, path in self.routes()
            if method == "GET" and path not in UNREADABLE
            for response in [self.first.get(self.filled(path))]
        }


GRAPH = {
    "version": 1,
    "nodes": [
        {"version": 1, "key": key, "type": key, "title": key, "position": {"x": 0, "y": 0}, "settings": {}}
        for key in ("start", "end")
    ],
    "edges": [{"source": "start", "handle": "out", "target": "end"}],
}
CHUNKING = {"chunking": {"mode": "general"}}
NIL = "00000000-0000-0000-0000-000000000000"
BODIES: dict[str, Any] = {
    "PUT /system/workspaces/{workspace_id}/lock": {"locked": True},
    "PUT /system/workspaces/{workspace_id}/quotas": {"agents": 1},
    "POST /system/workspaces/{workspace_id}/models": {
        "alias": "Taken over",
        "kind": "chat",
        "credential_id": NIL,
        "upstream_model": "m",
    },
    "PUT /system/workspaces/{workspace_id}/models/{model_id}": {"credential_id": NIL, "upstream_model": "m"},
    "PUT /system/credentials/{credential_id}": {"label": "Taken over", "values": {}},
    "POST /system/credentials/{credential_id}/check": {"kind": "chat", "model": "m"},
    "PUT /app-tools/{tool_id}": {"app_id": NIL, "name": "taken_over", "description": "x"},
    "POST /approvals/{request_id}/decision": {"decision": "approve"},
    "PUT /apps/{app_id}": {"name": "Taken over"},
    "POST /apps/{app_id}/deployments": {"kind": "api", "name": "Mine"},
    "PUT /apps/{app_id}/deployments/api": {"enabled": True},
    "PUT /apps/{app_id}/deployments/console": {"enabled": True},
    "PUT /apps/{app_id}/deployments/standalone": {"enabled": True, "access_mode": "public"},
    "PUT /apps/{app_id}/prompt/draft": {"content": "Taken over"},
    "POST /apps/{app_id}/prompt/rollback": {"version": 1},
    "POST /apps/{app_id}/tools": {"tool": "calculate"},
    "PUT /apps/{app_id}/tools/limits": {"max_tool_calls": 1},
    "PATCH /connections/{connection_id}": {"name": "Taken over"},
    "POST /members/{account_id}/password": {"password": "Taken-over1"},
    "PATCH /deployments/{deployment_id}": {"name": "Taken over"},
    "POST /deployments/{deployment_id}/api-keys": {"name": "Mine", "identity_mode": "server_key"},
    "PUT /deployments/{deployment_id}/workflows": {"workflow_tool_ids": []},
    "POST /deployments/{deployment_id}/signing-keys": {"label": "Mine", "public_jwk": JWK},
    "POST /deployments/{deployment_id}/verify-token": {"token": "x.y.z"},
    "PATCH /evaluation/question-sets/{set_id}": {"name": "Taken over"},
    "POST /evaluation/question-sets/{set_id}/questions": {"question": "Mine?"},
    "PATCH /evaluation/question-sets/{set_id}/questions/{question_id}": {"question": "Mine?"},
    "PUT /external-knowledge-apis/{api_id}": EXTERNAL,
    "PATCH /http-credentials/{credential_id}": {"name": "Taken over"},
    "PUT /http-tools/{import_id}": HTTP_TOOL,
    "PUT /knowledge-bases/{kb_id}": {"name": "Taken over"},
    "PUT /knowledge-bases/{kb_id}/document-properties": {"document_ids": [NIL], "values": {}},
    "POST /knowledge-bases/{kb_id}/documents/from-files": {"file_ids": [NIL]} | CHUNKING,
    "PUT /knowledge-bases/{kb_id}/documents/{doc_id}/enabled": {"enabled": False},
    "PUT /knowledge-bases/{kb_id}/documents/{doc_id}/segments/{segment_id}/enabled": {"enabled": False},
    "PUT /knowledge-bases/{kb_id}/property-fields": {"fields": []},
    "POST /knowledge-bases/{kb_id}/retrieval-test": {"query": "refunds"},
    "POST /knowledge-files/{file_id}/chunk-preview": CHUNKING,
    "PATCH /mcp-servers/{server_id}": {"name": "Taken over"},
    "POST /mcp-servers/{server_id}/approve": {"tools": []},
    "PATCH /providers/custom/{provider_id}": {"label": "Taken over", "base_url": LLM_URL},
    "POST /providers/custom/{provider_id}/check": {"model": "m"},
    "PUT /tool-imports/{import_id}": import_body(shop("/orders"), ["orders"]),
    "PUT /tool-imports/{import_id}/preview": {"document": shop("/orders")},
    "POST /workflow-requests/{request_id}": {"action": "accept"},
    "POST /workflows/runs/{run_id}/reconcile/{key}": {"decision": "retry_allowed", "reason": "x"},
    "POST /workflows/{workflow_id}/chats": {"connection_id": str(UUID(int=1)), "access_mode": "anyone"},
    "POST /workflows/{workflow_id}/chats/deployments": {"kind": "api", "name": "Site"},
    "PUT /workflow-tools/{tool_id}": {"name": "Taken over", "description": "x"},
    "PUT /workflows/{workflow_id}": {"name": "Taken over"},
    "PUT /workflows/{workflow_id}/draft": {"graph": GRAPH},
    "PUT /workflows/{workflow_id}/enabled": {"enabled": False},
    "PUT /workflows/{workflow_id}/pins/{key}/{handle}": {"outputs": {}},
    "POST /workflows/{workflow_id}/test-plan": {"expected_draft_updated_at": "2027-01-01T00:00:00Z"},
    "POST /workflows/{workflow_id}/test-run": {"expected_draft_updated_at": "2027-01-01T00:00:00Z"},
}
"""A valid body for each route that needs one, so a refusal is about the id and not about the body."""
FILE = {"file": ("policy.txt", b"Refunds take 30 days.")}
UPLOADS = {"POST /knowledge-bases/{kb_id}/documents"}
TELLS_NOTHING = {
    "DELETE /tool-imports/{import_id}": (204, ""),
    "DELETE /app-tools/{tool_id}": (204, ""),
    "DELETE /workflow-tools/{tool_id}": (204, ""),
    "DELETE /mcp-servers/{server_id}": (204, ""),
    "DELETE /apps/{app_id}/tools/{tool}": (204, ""),
    "GET /apps/{app_id}/usage": (200, "[]"),
    "GET /workflow-resources/claims/{workflow_id}": (200, "[]"),
    "GET /workflow-resources/marks/{workflow_id}": (200, "[]"),
    "DELETE /workflow-resources/marks/{workflow_id}/{node}": (204, ""),
    "GET /workflow-resources/files/{file_id}": (422, "file_missing"),
    "GET /workflow-resources/files/{file_id}/info": (422, "file_missing"),
    "DELETE /workflow-resources/claims/{workflow_id}/{claim_id}": (204, ""),
    "GET /workflow-services/{service}/choices/{lookup}": (422, "unknown_lookup"),
    "PUT /apps/{app_id}/deployments/console": (410, "console_reserved"),
}
"""Routes that answer an id of another workspace exactly as they answer an id that never existed, without a 404."""
UNREADABLE = {
    f"{API}/connections/{{connection_id}}/chats",
    f"{API}/workflow-services/{{service}}/choices/{{lookup}}",
    f"{API}/evaluation/runs/{{evaluation_id}}/result",
}
"""Routes left out of the comparison: two ask another service, one writes the time into the file it builds."""


class Seeder:
    """Fills the first workspace through the API, and with rows where the API would call another service."""

    def __init__(self, client: TestClient, csrf: dict[str, str], sessions: sessionmaker[Session]) -> None:
        self.client, self.csrf, self.sessions = client, csrf, sessions
        services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
        self.cipher, self.mcp = services.connections.cipher, services.mcp_servers.connections
        self.external = services.external_knowledge.cipher
        self.workspace = UUID(client.get(f"{API}/me").json()["workspace_id"])

    def call(self, method: str, path: str, **body: Any) -> Any:
        response = self.client.request(method, f"{API}{path}", headers=self.csrf, **body)
        assert response.status_code < 300, f"{method} {path}: {response.text}"
        return response.json() if response.content else None

    def post(self, path: str, body: Any = None) -> Any:
        return self.call("POST", path, json=body)

    def row(self, row: TypeBase) -> str:
        with self.sessions.begin() as session:
            session.add(row)
        return str(row.id)  # pyrefly: ignore[missing-attribute]

    def run(self) -> dict[str, str]:
        self.call("PUT", "/providers/openai/credentials", json={"values": {"api_key": "sk-test-0"}})
        return self.agent() | self.knowledge() | self.tools() | self.workflow() | self.evaluation()

    def agent(self) -> dict[str, str]:
        app = self.post("/apps", {"name": "Support"})["id"]
        self.app = app
        model = {"provider": "openai", "model": "gpt-test"}
        self.call("PUT", f"/apps/{app}", json={"name": "Support", "model": model})
        self.call("PUT", f"/apps/{app}/prompt/draft", json={"content": "Help."})
        self.post(f"/apps/{app}/prompt/publish")
        page = self.call("PUT", f"/apps/{app}/deployments/standalone", json={"enabled": True, "access_mode": "private"})
        api = self.post(f"/apps/{app}/deployments", {"kind": "api", "name": "Server"})["id"]
        key = self.post(f"/deployments/{api}/api-keys", {"name": "Key", "identity_mode": "server_key"})
        self.post(f"/apps/{app}/tools", {"tool": "calculate"})
        member = {"email": "staff@example.com", "name": "Staff", "password": "Staff-password1", "role": "member"}
        return {
            **self.lent_model(),
            "app_id": app,
            "tool": "calculate",
            "code": page["code"],
            "deployment_id": api,
            "api-keys/key_id": key["id"],
            "approvals/request_id": self.approval(UUID(app), UUID(api)),
            "conversation_id": self.conversation,
            "signing-keys/key_id": self.signing_key(api),
            "account_id": self.post("/members", member)["account_id"],
            "provider_id": self.post("/providers/custom", {"label": "Lan", "base_url": LLM_URL})["id"],
        }

    def signing_key(self, deployment: str) -> str:
        jwk = json.loads(ECAlgorithm.to_jwk(ec.generate_private_key(ec.SECP256R1()).public_key())) | {"kid": "k1"}
        path = f"/deployments/{deployment}/signing-keys"
        return self.post(path, {"label": "Portal", "public_jwk": jwk})["id"]

    def approval(self, app: UUID, deployment: UUID) -> str:
        """A tool call that waits for an admin, with the chat it belongs to."""
        scope = {"workspace_id": self.workspace, "app_id": app}
        now = datetime.now(UTC)
        user = EndUser(**scope, deployment_id=deployment, subject="an", is_anonymous=False, last_seen_at=now)
        self.row(user)
        chat = {**scope, "end_user_id": user.id}
        conversation = Conversation(**chat, deployment_id=deployment)
        self.conversation = self.row(conversation)
        message = Message(**chat, conversation_id=conversation.id, deployment_id=deployment, query="How much?")
        self.row(message)
        return self.row(
            ApprovalRequest(
                **chat,
                conversation_id=conversation.id,
                run_id=message.id,
                pause=1,
                call_id="c1",
                tool="calculate",
                arguments={},
                arguments_hash="0" * 64,
                approver=ToolApprover.ADMIN,
                on_timeout=ApprovalDecision.REJECT,
                expires_at=now + timedelta(days=1),
            )
        )

    def lent_model(self) -> dict[str, str]:
        workspace = self.call("GET", "/me")["workspace_id"]
        key = {"provider": "openai", "label": "Operator", "values": {"api_key": "sk-test-1"}}
        credential = self.post("/system/credentials", key)["id"]
        model = {"alias": "Lent", "kind": "chat", "credential_id": credential, "upstream_model": "gpt-test"}
        added = self.post(f"/system/workspaces/{workspace}/models", model)["models"]
        return {
            "workspaces/workspace_id": workspace,
            "credentials/credential_id": credential,
            "models/model_id": added[0]["id"],
        }

    def knowledge(self) -> dict[str, str]:
        kb = self.post("/knowledge-bases", {"name": "Policies"})["id"]
        doc = self.call("POST", f"/knowledge-bases/{kb}/documents", files=FILE)["id"]
        segment = Segment(
            workspace_id=self.workspace,
            knowledge_base_id=UUID(kb),
            document_id=UUID(doc),
            position=0,
            content="Refunds take 30 days.",
            content_hash="0" * 64,
            char_count=21,
        )
        external = ExternalKnowledgeApi(
            workspace_id=self.workspace,
            name="Wiki",
            endpoint="https://wiki.example.com",
            encrypted_api_key=self.external.encrypt("wiki-key-0123456789", f"external-knowledge:{self.workspace}"),
        )
        return {
            "kb_id": kb,
            "doc_id": doc,
            "segment_id": self.row(segment),
            "knowledge-files/file_id": self.call("POST", "/knowledge-files", files=FILE)["id"],
            "api_id": self.row(external),
        }

    def tools(self) -> dict[str, str]:
        connection = ChannelConnection(
            workspace_id=self.workspace,
            channel="telegram",
            name="News",
            account_id="1",
            account_name="News",
            encrypted_credentials="",
        )
        connection.encrypted_credentials = self.cipher.encrypt(
            '{"bot_token": "1:secret-token"}', f"channel-connection:{self.workspace}:{connection.id}"
        )
        connection_id = self.connection = self.row(connection)
        server = McpServer(
            workspace_id=self.workspace,
            name="CRM",
            identifier="crm",
            url_hash="0" * 64,
            encrypted_connection="",
            auth=McpAuthKind.NONE,
            grant=McpGrant.AUTHORIZATION_CODE,
            timeout_seconds=10,
            status=McpServerStatus.ACTIVE,
        )
        server.encrypted_connection = self.mcp.seal(
            WorkspaceId(self.workspace),
            McpServerId(server.id),
            McpConnection("https://crm.example.com/mcp", {}, McpOAuth()),
        )
        credential = {
            "name": "Shop",
            "kind": "bearer",
            "allowed_hosts": ["shop.example.com"],
            "values": {"token": "t" * 9},
        }
        return {
            "tool_id": self.post("/app-tools", {"app_id": self.app, "name": "ask_support", "description": "Ask."})[
                "id"
            ],
            "tool-imports/import_id": self.post("/tool-imports", import_body(shop("/orders"), ["orders"]))["id"],
            "http-tools/import_id": self.post("/http-tools", HTTP_TOOL)["id"],
            "credential_id": self.post("/http-credentials", credential)["id"],
            "connection_id": connection_id,
            "server_id": self.row(server),
        }

    def workflow(self) -> dict[str, str]:
        workflow = self.post("/workflows", {"name": "Daily"})["id"]
        self.call("PUT", f"/workflows/{workflow}/draft", json={"graph": GRAPH})
        version = self.post(f"/workflows/{workflow}/publish")
        self.call("PUT", f"/workflows/{workflow}/enabled", json={"enabled": True})
        tool = self.post("/workflow-tools", {"workflow_id": workflow, "name": "Daily", "description": "Start it."})
        self.post(f"/apps/{self.app}/tools", {"tool": tool["tool_name"]})
        run = self.row(
            WorkflowRun(
                workspace_id=self.workspace,
                workflow_id=UUID(workflow),
                version=1,
                trigger=RunTrigger.MANUAL,
                status=WorkflowRunStatus.WAITING,
                graph=GRAPH,
                start={},
            )
        )
        self.row(
            WorkflowNodeRun(
                workspace_id=self.workspace, run_id=UUID(run), node_key="start", status=NodeRunStatus.SUCCEEDED
            )
        )
        request = WorkflowRequest(
            workspace_id=self.workspace,
            run_id=UUID(run),
            node_key="start",
            kind="approval",
            message="Go?",
            details={},
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
        claim = WorkflowClaim(
            workspace_id=self.workspace,
            workflow_id=UUID(workflow),
            node="start",
            digest="0" * 64,
            run_id=UUID(run),
            state="confirmed",
        )
        self.row(
            WorkflowMark(
                workspace_id=self.workspace, workflow_id=UUID(workflow), node="start", mode="higher", value="5"
            )
        )
        hidden = App(
            workspace_id=self.workspace,
            name="Bots",
            managed=MANAGED_WORKFLOW_CHAT,
            workflow_id=UUID(workflow),
            workflow_node=CHAT_NODE,
        )
        self.row(hidden)
        bot = Deployment(
            workspace_id=self.workspace,
            app_id=hidden.id,
            kind=DeploymentKind.CHANNEL,
            name="News bot",
            code="news-bot",
            site_key=None,
            enabled=False,
            connection_id=UUID(self.connection),
        )
        file = self.call("POST", "/workflow-resources/files", files={"file": ("a.txt", b"hello")})
        return {
            "workflow_id": workflow,
            "service": "coingecko",
            "lookup": "none",
            "workflow-tools/tool_id": tool["id"],
            "version": str(version["version"]),
            "run_id": run,
            "key": "start",
            "handle": "out",
            "node": "start",
            "workflow-requests/request_id": self.row(request),
            "claim_id": self.row(claim),
            "bot_id": self.row(bot),
            "files/file_id": file["file_id"],
        }

    def evaluation(self) -> dict[str, str]:
        questions = {"file": ("q.csv", b"question\nHow long do refunds take?\n")}
        set_id = self.call("POST", "/evaluation/question-sets", files=questions, data={"name": "Basics"})["id"]
        run = {
            "question_set_id": set_id,
            "app_id": self.app,
            "variants": [{}],
            "metrics": ["context_relevance"],
            "judge": {"provider": "openai", "model": "gpt-judge"},
        }
        return {
            "set_id": set_id,
            "question_id": self.call("GET", f"/evaluation/question-sets/{set_id}")["items"][0]["id"],
            "evaluation_id": self.post("/evaluation/runs", run)["id"],
        }


@pytest.fixture
def two(integration_settings: DawkeepSettings, session_factory: sessionmaker[Session]) -> Iterator[Two]:
    app = create_app(integration_settings.model_copy(update={"PUBLIC_URL": "https://chat.example.com"}))
    with TestClient(app) as first:
        first.post(f"{API}/setup", json=OWNER)
        first.post(f"{API}/login", json={"email": OWNER["email"], "password": OWNER["password"]})
        first_csrf = {"X-CSRF-Token": first.cookies["csrf_token"]}
        first.put(f"{API}/system/sign-up", json={"enabled": True}, headers=first_csrf)
        second = TestClient(app)
        assert second.post(f"{API}/sign-up", json=VISITOR).status_code == 201
        seeder = Seeder(first, first_csrf, session_factory)
        ids = seeder.run()
        for use in ("webhook", "form"):  # The first read creates the address.
            seeder.call("GET", f"/workflows/{ids['workflow_id']}/{use}")
        yield Two(first, second, first_csrf, {"X-CSRF-Token": second.cookies["csrf_token"]}, ids)
