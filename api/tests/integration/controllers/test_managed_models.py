"""Models the operator lends to a workspace (spec P6-10, section 2b).

Only the real plugins are replaced, so every call goes the way it goes in production.
"""

from collections.abc import AsyncIterator
from dataclasses import replace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from extensions.application_services import ApplicationServices
from libs.caller import WorkspaceId
from providers.embedding.openai import OpenAIEmbeddingPlugin
from providers.model.openai import OpenAIModelPlugin
from services.embeddings.contracts import EmbedDocumentsRequest, RawEmbeddings
from tests.integration.controllers.test_system_admin import API, OWNER, VISITOR, csrf, sign_in, workspace
from tests.integration.controllers.test_widget_chat import InlineQueue, sse

KEY = "sk-operator-0123456789"
REAL_MODEL = "gpt-real-behind-it"
REAL_EMBEDDER = "text-embedding-3-small"
seen: list[tuple[str, str]] = []
"""The key and model of every call that reached the real plugins."""


@pytest.fixture(autouse=True)
def real_plugins(monkeypatch: pytest.MonkeyPatch) -> None:
    seen.clear()

    async def stream(_: list[ModelMessage], __: AgentInfo) -> AsyncIterator[str]:
        yield "Hello from the lent model."

    def answer(_: list[ModelMessage], __: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[TextPart("Summary.")])

    def build(_: OpenAIModelPlugin, credentials: dict[str, str], model: str, __: object) -> FunctionModel:
        seen.append((credentials["api_key"], model))
        return FunctionModel(answer, stream_function=stream)

    def embed(_: object, credentials: dict[str, str], model: str, texts: list[str], __: object) -> RawEmbeddings:
        seen.append((credentials["api_key"], model))
        return RawEmbeddings([[1.0, 0.0] for _ in texts], input_tokens=7)

    monkeypatch.setattr(OpenAIModelPlugin, "build_model", build)
    monkeypatch.setattr(OpenAIEmbeddingPlugin, "embed", embed)


@pytest.fixture
def visitor(client: TestClient) -> TestClient:
    client.post(f"{API}/setup", json=OWNER)
    sign_in(client, OWNER)
    client.put(f"{API}/system/sign-up", json={"enabled": True}, headers=csrf(client))
    other = TestClient(client.app)
    assert other.post(f"{API}/sign-up", json=VISITOR).status_code == 201
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    chat = replace(services.chat, queue=InlineQueue(services.chat_runs))
    client.app.state.services = replace(services, chat=chat)  # pyrefly: ignore[missing-attribute]
    return other


class Operator:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.workspace = f"{API}/system/workspaces/{workspace(client, 'Mine')['id']}"
        body = {"provider": "openai", "label": "Main key", "values": {"api_key": KEY}}
        self.credential = client.post(f"{API}/system/credentials", json=body, headers=csrf(client)).json()

    def lend(self, alias: str, kind: str = "chat", upstream: str = REAL_MODEL) -> dict:
        body = {"alias": alias, "kind": kind, "credential_id": self.credential["id"], "upstream_model": upstream}
        answer = self.client.post(f"{self.workspace}/models", json=body, headers=csrf(self.client))
        assert answer.status_code == 201, answer.text
        return next(m for m in answer.json()["models"] if m["alias"] == alias)

    def limit(self, tokens: int | None) -> None:
        body = {"monthly_tokens": tokens}
        assert self.client.put(f"{self.workspace}/monthly-tokens", json=body, headers=csrf(self.client)).is_success

    def view(self) -> dict:
        return self.client.get(f"{self.workspace}/models").json()


@pytest.fixture
def operator(client: TestClient, visitor: TestClient) -> Operator:
    return Operator(client)


def create_app(visitor: TestClient, model: str) -> tuple[int, dict]:
    body = {"name": "Helper", "model": {"provider": "harness", "model": model}}
    answer = visitor.post(f"{API}/apps", json=body, headers=csrf(visitor))
    return answer.status_code, answer.json()


def ask(visitor: TestClient, operator: Operator, app_id: str) -> list[tuple[str | None, str, dict]]:
    """Sent through the operator's client: only that one keeps the event loop its Redis connection belongs to."""
    session = visitor.post(f"{API}/apps/{app_id}/playground/session", headers=csrf(visitor)).json()
    headers = {"Authorization": f"Bearer {session['token']}"}
    return sse(operator.client.post("/widget/api/chat", json={"query": "Hi"}, headers=headers).text)


def draft_prompt(visitor: TestClient, app_id: str) -> None:
    visitor.put(f"{API}/apps/{app_id}/prompt/draft", json={"content": "Help."}, headers=csrf(visitor))


def test_the_provider_appears_with_fixed_models_and_shows_nothing_behind_them(
    visitor: TestClient, operator: Operator
) -> None:
    assert "harness" not in [p["name"] for p in visitor.get(f"{API}/providers").json()]
    operator.lend("Fast")
    operator.lend("Search", "embedding", REAL_EMBEDDER)

    listed = visitor.get(f"{API}/providers")
    harness = next(p for p in listed.json() if p["name"] == "harness")
    embedders = visitor.get(f"{API}/embedding-providers").json()

    assert (harness["label"], harness["is_managed"], harness["configured"]) == ("Agent Harness", True, True)
    assert (harness["suggested_models"], harness["embedding_models"]) == (["Fast"], ["Search"])
    assert next(p for p in embedders if p["name"] == "harness")["models"] == ["Search"]
    assert REAL_MODEL not in listed.text
    assert KEY not in operator.client.get(f"{API}/system/credentials").text
    # The operator's own workspace was lent nothing.
    assert "harness" not in [p["name"] for p in operator.client.get(f"{API}/providers").json()]


def test_the_workspace_cannot_change_the_provider_or_pick_another_model(
    visitor: TestClient, operator: Operator
) -> None:
    operator.lend("Fast")
    path, headers = f"{API}/providers/harness", csrf(visitor)

    refused = [
        visitor.get(f"{path}/credentials"),
        visitor.put(f"{path}/credentials", json={"values": {"workspace_id": "x"}}, headers=headers),
        visitor.delete(f"{path}/credentials", headers=headers),
        visitor.post(f"{path}/models", json={"model": "mine"}, headers=headers),
    ]

    assert [(r.status_code, r.json()["code"]) for r in refused] == [(403, "provider_managed")] * 4
    status, body = create_app(visitor, REAL_MODEL)
    assert (status, body["code"]) == (422, "model_not_available")
    assert create_app(visitor, "Fast")[0] == 201


def test_a_chat_runs_on_the_operators_key_until_the_tokens_are_used_up(visitor: TestClient, operator: Operator) -> None:
    operator.lend("Fast")
    app_id = create_app(visitor, "Fast")[1]["id"]
    draft_prompt(visitor, app_id)

    assert ask(visitor, operator, app_id)[-1][1] == "message_end"

    view = operator.view()
    assert set(seen) == {(KEY, REAL_MODEL)}
    assert view["used_tokens"] > 0
    [row] = view["usage"]
    assert (row["alias"], row["upstream_model"]) == ("Fast", REAL_MODEL)
    assert row["input_tokens"] + row["output_tokens"] == view["used_tokens"]

    operator.limit(view["used_tokens"])
    frames = ask(visitor, operator, app_id)
    assert frames[-1][1] == "error"
    assert operator.view()["used_tokens"] == view["used_tokens"]

    operator.limit(None)
    assert ask(visitor, operator, app_id)[-1][1] == "message_end"


def test_a_new_model_behind_the_name_is_used_at_once(visitor: TestClient, operator: Operator) -> None:
    model = operator.lend("Fast")
    app_id = create_app(visitor, "Fast")[1]["id"]
    draft_prompt(visitor, app_id)
    body = {"credential_id": operator.credential["id"], "upstream_model": "gpt-next"}

    changed = operator.client.put(
        f"{operator.workspace}/models/{model['id']}", json=body, headers=csrf(operator.client)
    )
    ask(visitor, operator, app_id)

    assert changed.status_code == 200
    assert seen[-1] == (KEY, "gpt-next")


def test_embeddings_are_counted_and_keep_their_model_while_used(visitor: TestClient, operator: Operator) -> None:
    model = operator.lend("Search", "embedding", REAL_EMBEDDER)
    checked = visitor.post(
        f"{API}/embedding-providers/harness/check", json={"model": "Search"}, headers=csrf(visitor)
    ).json()
    assert (checked["ok"], checked["dimension"], operator.view()["used_tokens"]) == (True, 2, 7)

    embedding = {"provider": "harness", "model": "Search"}
    kb = {"name": "Docs", "embedding": embedding}
    created = visitor.post(f"{API}/knowledge-bases", json=kb, headers=csrf(visitor))
    assert created.status_code == 201, created.text

    body = {"credential_id": operator.credential["id"], "upstream_model": "text-embedding-3-large"}
    changed = operator.client.put(
        f"{operator.workspace}/models/{model['id']}", json=body, headers=csrf(operator.client)
    )
    assert (changed.status_code, changed.json()["used_by"][0]["name"]) == (409, "Docs")

    # Its vectors belong to the old model, so the name is not lent again while they are in use.
    path = f"{operator.workspace}/models"
    operator.client.delete(f"{path}/{model['id']}", params={"force": True}, headers=csrf(operator.client))
    again = operator.client.post(
        path, json=body | {"alias": "Search", "kind": "embedding"}, headers=csrf(operator.client)
    )
    assert (again.status_code, again.json()["code"]) == (409, "managed_name_reserved")


def test_vectors_of_the_model_before_are_not_reused(visitor: TestClient, operator: Operator) -> None:
    model = operator.lend("Search", "embedding", REAL_EMBEDDER)
    services: ApplicationServices = visitor.app.state.services  # pyrefly: ignore[missing-attribute]
    workspace_id = WorkspaceId(UUID(visitor.get(f"{API}/me").json()["workspace_id"]))
    request = EmbedDocumentsRequest(workspace_id, "harness", "Search", ["Refunds take 5 days."])

    services.embeddings.embed_documents(request)
    services.embeddings.embed_query(workspace_id, "harness", "Search", "refunds")
    assert services.embeddings.embed_documents(request).cached == 1

    body = {"credential_id": operator.credential["id"], "upstream_model": "text-embedding-3-large"}
    operator.client.put(f"{operator.workspace}/models/{model['id']}", json=body, headers=csrf(operator.client))

    assert services.embeddings.embed_documents(request).cached == 0
    assert services.embeddings.embed_query(workspace_id, "harness", "Search", "refunds").cached == 0
    assert seen[-1] == (KEY, "text-embedding-3-large")


def test_a_used_model_is_removed_only_when_forced(visitor: TestClient, operator: Operator) -> None:
    model = operator.lend("Fast")
    app_id = create_app(visitor, "Fast")[1]["id"]
    draft_prompt(visitor, app_id)
    path, headers = f"{operator.workspace}/models/{model['id']}", csrf(operator.client)
    key = f"{API}/system/credentials/{operator.credential['id']}"

    kept = operator.client.delete(path, headers=headers)
    assert (kept.status_code, kept.json()["code"]) == (409, "managed_model_in_use")
    assert {u["kind"] for u in kept.json()["used_by"]} == {"agent"}
    assert "Helper" in [u["name"] for u in kept.json()["used_by"]]
    assert operator.client.delete(key, headers=headers).json()["code"] == "system_credential_in_use"

    assert operator.client.delete(path, params={"force": True}, headers=headers).status_code == 204
    assert operator.client.delete(key, headers=headers).status_code == 204
    assert ask(visitor, operator, app_id)[-1][1] == "error"
    assert "harness" not in [p["name"] for p in visitor.get(f"{API}/providers").json()]


def test_names_and_kinds_are_checked(operator: Operator) -> None:
    operator.lend("Fast")
    body = {"alias": "Fast", "kind": "chat", "credential_id": operator.credential["id"], "upstream_model": "m"}
    headers = csrf(operator.client)

    taken = operator.client.post(f"{operator.workspace}/models", json=body, headers=headers)
    label = operator.client.post(
        f"{API}/system/credentials",
        json={"provider": "anthropic", "label": "Main key", "values": {"api_key": KEY}},
        headers=headers,
    )
    other = operator.client.post(
        f"{API}/system/credentials",
        json={"provider": "anthropic", "label": "Claude", "values": {"api_key": KEY}},
        headers=headers,
    ).json()
    unsupported = operator.client.post(
        f"{operator.workspace}/models",
        json=body | {"alias": "Vectors", "kind": "embedding", "credential_id": other["id"]},
        headers=headers,
    )

    assert (taken.json()["code"], label.json()["code"]) == ("name_taken", "name_taken")
    assert (unsupported.status_code, unsupported.json()["code"]) == (422, "unsupported_model_kind")
