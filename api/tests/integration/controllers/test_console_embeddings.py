"""Embedding providers through the Admin API, and the offline check when a knowledge base picks one."""

from fastapi.testclient import TestClient

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "owner-password"}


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
