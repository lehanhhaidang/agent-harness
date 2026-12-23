"""Embedding providers through the Admin API, and the offline check when a knowledge base picks one."""

import pytest
from fastapi.testclient import TestClient

from enums.providers import ProviderErrorKind
from providers.embedding.openai import OpenAIEmbeddingPlugin
from services.embeddings.contracts import EmbeddingError, RawEmbeddings

DEFAULT_URL = "/console/api/embedding-providers/default"

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "Owner-password1"}


def signed_in(client: TestClient) -> dict[str, str]:
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def save_openai(client: TestClient, csrf: dict[str, str], base_url: str = "") -> None:
    values = {"api_key": "sk-test", "base_url": base_url}
    response = client.put("/console/api/providers/openai/credentials", json={"values": values}, headers=csrf)
    assert response.status_code == 200, response.text


def kb_body(provider: str | None, model: str | None) -> dict:
    return {"name": "HR", "embedding": {"provider": provider, "model": model}}


def test_providers_list_shows_which_are_configured(client: TestClient) -> None:
    csrf = signed_in(client)
    providers = client.get("/console/api/embedding-providers").json()
    assert [(p["name"], p["label"], p["configured"], p["models"]) for p in providers] == [
        ("openai", "OpenAI", False, []),
        ("openrouter", "OpenRouter", False, []),
    ]
    assert [p["suggested_models"][0] for p in providers] == ["text-embedding-3-small", "openai/text-embedding-3-small"]

    save_openai(client, csrf)

    configured = {p["name"]: p["configured"] for p in client.get("/console/api/embedding-providers").json()}
    assert configured == {"openai": True, "openrouter": False}


def test_no_model_is_suggested_for_another_service_behind_the_base_url(client: TestClient) -> None:
    csrf = signed_in(client)
    save_openai(client, csrf, base_url="https://llm.example.com/v1")

    openai = client.get("/console/api/embedding-providers").json()[0]
    assert (openai["configured"], openai["suggested_models"]) == (True, [])


def test_knowledge_base_embedding_is_checked_without_calling_the_provider(client: TestClient) -> None:
    csrf = signed_in(client)

    unsupported = client.post("/console/api/knowledge-bases", json=kb_body("anthropic", "x"), headers=csrf)
    assert (unsupported.status_code, unsupported.json()["code"]) == (422, "invalid_knowledge_settings")
    not_configured = client.post("/console/api/knowledge-bases", json=kb_body("openai", "small"), headers=csrf)
    assert "credentials" in not_configured.json()["message"]

    save_openai(client, csrf)
    created = client.post(
        "/console/api/knowledge-bases", json=kb_body("openai", "text-embedding-3-small"), headers=csrf
    )
    assert created.status_code == 201, created.text


def test_check_reports_problems_without_raising(client: TestClient) -> None:
    csrf = signed_in(client)
    url = "/console/api/embedding-providers/openai/check"

    missing = client.post(url, json={"model": "m"}, headers=csrf).json()
    assert (missing["ok"], missing["error_kind"]) == (False, "invalid_request")

    save_openai(client, csrf, base_url="http://169.254.169.254/v1")
    blocked = client.post(url, json={"model": "m"}, headers=csrf).json()
    assert (blocked["ok"], blocked["error_kind"], blocked["dimension"]) == (False, "blocked_address", None)


def test_embedding_endpoints_need_a_session(client: TestClient) -> None:
    assert client.get("/console/api/embedding-providers").status_code == 401


def test_default_embedding_is_automatic_until_one_is_chosen(client: TestClient) -> None:
    csrf = signed_in(client)
    assert client.get(DEFAULT_URL).json() == {"embedding": None, "automatic": True}

    save_openai(client, csrf)
    first = {"provider": "openai", "model": "text-embedding-3-small"}
    assert client.get(DEFAULT_URL).json() == {"embedding": first, "automatic": True}


def test_default_embedding_is_saved_only_when_the_test_call_works(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    csrf = signed_in(client)
    save_openai(client, csrf)
    asked: list[str] = []

    def embed(_plugin: object, _credentials: object, model: str, *_: object) -> RawEmbeddings:
        asked.append(model)
        if model == "refused":
            raise EmbeddingError(ProviderErrorKind.AUTH, "refused")
        return RawEmbeddings(vectors=[[1.0, 0.0]], input_tokens=1)

    monkeypatch.setattr(OpenAIEmbeddingPlugin, "embed", embed)

    def choose(model: str | None) -> dict:
        embedding = {"provider": "openai", "model": model} if model else None
        response = client.put(DEFAULT_URL, json={"embedding": embedding}, headers=csrf)
        assert response.status_code == 200, response.text
        return response.json()

    large = {"embedding": {"provider": "openai", "model": "large"}, "automatic": False}
    assert choose("large") == {"ok": True, "error_kind": None, "default": large}
    assert choose("refused") == {"ok": False, "error_kind": "auth", "default": large}
    assert client.get(DEFAULT_URL).json() == large

    # Without the key it cannot be used; the choice is kept for when the key is back.
    client.delete("/console/api/providers/openai/credentials", headers=csrf)
    assert client.get(DEFAULT_URL).json() == {"embedding": None, "automatic": True}
    save_openai(client, csrf)
    assert client.get(DEFAULT_URL).json() == large

    assert choose(None)["default"]["automatic"] is True
    assert asked == ["large", "refused"]


def test_default_embedding_needs_a_connected_provider(client: TestClient) -> None:
    csrf = signed_in(client)
    body = {"embedding": {"provider": "openai", "model": "text-embedding-3-small"}}
    refused = client.put(DEFAULT_URL, json=body, headers=csrf).json()
    assert (refused["ok"], refused["error_kind"]) == (False, "invalid_request")
    assert client.get(DEFAULT_URL).json() == {"embedding": None, "automatic": True}
