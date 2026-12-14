"""The headless `/v1` API end to end (spec P2-06): real PostgreSQL and Redis, runs executed inline."""

import json
from collections.abc import Iterator
from dataclasses import replace

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from jwt.algorithms import ECAlgorithm

from extensions.application_services import ApplicationServices
from tests.fakes.host_identity import KEY_ID, HostIdentity, running_host
from tests.integration.controllers.test_widget_chat import OWNER, ready_app, sse, use_scripted_model


@pytest.fixture(scope="module")
def host() -> Iterator[HostIdentity]:
    with running_host() as identity:
        yield identity


def sign_in(client: TestClient) -> dict[str, str]:
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def guest_role_id(client: TestClient, app: dict) -> str:
    roles = client.get(f"/console/api/apps/{app['id']}/roles").json()
    return next(role["id"] for role in roles if role["name"] == "guest")


def api_deployment(client: TestClient, app: dict, csrf: dict[str, str]) -> dict:
    response = client.put(f"/console/api/apps/{app['id']}/deployments/api", json={"enabled": True}, headers=csrf)
    assert response.status_code == 200, response.text
    assert response.json()["kind"] == "api"
    return response.json()


def create_key(client: TestClient, deployment: dict, csrf: dict[str, str], **body: object) -> dict:
    response = client.post(f"/console/api/deployments/{deployment['id']}/api-keys", json=body, headers=csrf)
    assert response.status_code == 201, response.text
    return response.json()


def bearer(key: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {key['secret']}"}


@pytest.fixture
def fixed_key(client: TestClient) -> tuple[dict, dict, dict]:
    """(app, api deployment, fixed-roles key with the `guest` role)."""
    app = ready_app(client)
    csrf = sign_in(client)
    deployment = api_deployment(client, app, csrf)
    key = create_key(
        client,
        deployment,
        csrf,
        name="Telegram bot",
        identity_mode="fixed_roles",
        role_ids=[guest_role_id(client, app)],
    )
    client.cookies.clear()
    return app, deployment, key


def test_key_is_shown_once_and_stored_as_a_hash(client: TestClient, fixed_key: tuple[dict, dict, dict]) -> None:
    _, deployment, key = fixed_key
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]

    assert key["secret"].startswith("harness_sk_")
    assert len(key["secret"]) == len("harness_sk_") + 43
    assert key["key_prefix"] == key["secret"][:12]
    sign_in(client)
    listed = client.get(f"/console/api/deployments/{deployment['id']}/api-keys").json()
    assert [item["id"] for item in listed] == [key["id"]]
    assert "secret" not in listed[0]
    with services.resources.engine.connect() as connection:
        stored = connection.exec_driver_sql("SELECT key_hash, key_prefix FROM deployment_api_keys").all()
    assert key["secret"] not in json.dumps([list(row) for row in stored])


def test_blocking_chat_answers_and_latest_continues_the_conversation(
    client: TestClient, fixed_key: tuple[dict, dict, dict]
) -> None:
    _, _, key = fixed_key
    use_scripted_model(client, ["Twelve", " days."])
    body = {"query": "How many leave days?", "external_user_id": "tg-1", "conversation_id": "latest"}

    first = client.post("/v1/chat/messages", json=body, headers=bearer(key))
    second = client.post("/v1/chat/messages", json={**body, "query": "And sick days?"}, headers=bearer(key))

    assert first.status_code == 200, first.text
    assert (first.json()["status"], first.json()["answer"]) == ("succeeded", "Twelve days.")
    assert first.json()["usage"] is not None
    assert first.json()["latency_ms"] is not None
    assert second.json()["conversation_id"] == first.json()["conversation_id"]
    other = client.post("/v1/chat/messages", json={**body, "external_user_id": "tg-2"}, headers=bearer(key))
    assert other.json()["conversation_id"] != first.json()["conversation_id"]


def test_streaming_returns_the_widget_event_stream(client: TestClient, fixed_key: tuple[dict, dict, dict]) -> None:
    _, _, key = fixed_key
    use_scripted_model(client, ["Hi"])

    response = client.post(
        "/v1/chat/messages", json={"query": "Hello", "response_mode": "streaming"}, headers=bearer(key)
    )

    assert response.headers["content-type"].startswith("text/event-stream")
    assert [event for _, event, _ in sse(response.text) if event != "ping"][-1] == "message_end"


def test_rotating_a_key_keeps_history_and_revoked_keys_fail_at_once(
    client: TestClient, fixed_key: tuple[dict, dict, dict]
) -> None:
    app, deployment, old_key = fixed_key
    use_scripted_model(client, ["Hi"])
    body = {"query": "Hello", "external_user_id": "tg-1", "conversation_id": "latest"}
    first = client.post("/v1/chat/messages", json=body, headers=bearer(old_key)).json()

    csrf = sign_in(client)
    new_key = create_key(
        client, deployment, csrf, name="Rotated", identity_mode="fixed_roles", role_ids=[guest_role_id(client, app)]
    )
    revoked = client.delete(f"/console/api/deployments/{deployment['id']}/api-keys/{old_key['id']}", headers=csrf)
    client.cookies.clear()

    assert revoked.status_code == 204
    refused = client.post("/v1/chat/messages", json=body, headers=bearer(old_key))
    assert (refused.status_code, refused.json()["code"]) == (401, "invalid_api_key")
    assert refused.headers["WWW-Authenticate"] == "Bearer"
    again = client.post("/v1/chat/messages", json=body, headers=bearer(new_key)).json()
    assert again["conversation_id"] == first["conversation_id"]
    listed = client.get("/v1/conversations?external_user_id=tg-1", headers=bearer(new_key)).json()
    assert [row["id"] for row in listed] == [first["conversation_id"]]
    assert client.get("/v1/conversations?external_user_id=tg-2", headers=bearer(new_key)).json() == []


def test_unknown_key_and_disabled_deployment_look_the_same(
    client: TestClient, fixed_key: tuple[dict, dict, dict]
) -> None:
    app, _, key = fixed_key
    unknown = client.post("/v1/chat/messages", json={"query": "Hi"}, headers={"Authorization": "Bearer harness_sk_x"})
    csrf = sign_in(client)
    client.put(f"/console/api/apps/{app['id']}/deployments/api", json={"enabled": False}, headers=csrf)
    client.cookies.clear()
    disabled = client.post("/v1/chat/messages", json={"query": "Hi"}, headers=bearer(key))
    missing = client.post("/v1/chat/messages", json={"query": "Hi"})

    assert {(r.status_code, r.json()["code"]) for r in (unknown, disabled, missing)} == {(401, "invalid_api_key")}


def test_identity_mismatches_are_refused(client: TestClient, fixed_key: tuple[dict, dict, dict]) -> None:
    _, _, key = fixed_key
    with_token = client.post(
        "/v1/chat/messages", json={"query": "Hi"}, headers={**bearer(key), "X-Harness-User-Token": "a.b.c"}
    )
    bad_user = client.post("/v1/chat/messages", json={"query": "Hi", "external_user_id": "a\nb"}, headers=bearer(key))

    assert (with_token.status_code, with_token.json()["code"]) == (422, "identity_mode_mismatch")
    assert (bad_user.status_code, bad_user.json()["code"]) == (422, "invalid_external_user_id")


def test_verified_user_key_takes_roles_from_the_host_token(client: TestClient, host: HostIdentity) -> None:
    app = ready_app(client)
    csrf = sign_in(client)
    deployment = api_deployment(client, app, csrf)
    public_jwk = json.loads(ECAlgorithm.to_jwk(host.private_key.public_key())) | {"kid": KEY_ID}
    added = client.post(
        f"/console/api/deployments/{deployment['id']}/signing-keys",
        json={"label": "Portal", "public_jwk": public_jwk},
        headers=csrf,
    )
    assert added.status_code == 201, added.text
    key = create_key(client, deployment, csrf, name="Portal backend", identity_mode="verified_user")
    client.cookies.clear()
    use_scripted_model(client, ["Hi"])

    token = host.sign({"sub": "u-42", "roles": ["guest"], "email": "u42@example.com"})
    ok = client.post("/v1/chat/messages", json={"query": "Hi"}, headers={**bearer(key), "X-Harness-User-Token": token})
    no_token = client.post("/v1/chat/messages", json={"query": "Hi"}, headers=bearer(key))
    forged = HostIdentity(private_key=ec.generate_private_key(ec.SECP256R1()), jwks_url=host.jwks_url).sign(
        {"sub": "u-42", "roles": ["guest"]}
    )
    bad = client.post(
        "/v1/chat/messages",
        json={"query": "Hi"},
        headers={**bearer(key), "X-Harness-User-Token": forged},
    )
    no_role = client.post(
        "/v1/chat/messages",
        json={"query": "Hi"},
        headers={**bearer(key), "X-Harness-User-Token": host.sign({"sub": "u-42", "roles": ["admin"]})},
    )
    with_external = client.post(
        "/v1/chat/messages",
        json={"query": "Hi", "external_user_id": "tg-1"},
        headers={**bearer(key), "X-Harness-User-Token": token},
    )

    assert ok.status_code == 200, ok.text
    assert (no_token.status_code, no_token.json()["code"]) == (401, "invalid_user_token")
    assert (bad.status_code, bad.json()["code"]) == (401, "invalid_user_token")
    assert (no_role.status_code, no_role.json()["code"]) == (403, "no_allowed_role")
    assert (with_external.status_code, with_external.json()["code"]) == (422, "identity_mode_mismatch")


def test_model_errors_use_their_http_status_in_blocking_mode(client: TestClient) -> None:
    app = ready_app(client, publish=False)
    csrf = sign_in(client)
    deployment = api_deployment(client, app, csrf)
    key = create_key(
        client, deployment, csrf, name="Bot", identity_mode="fixed_roles", role_ids=[guest_role_id(client, app)]
    )
    client.cookies.clear()
    use_scripted_model(client, ["unused"])

    response = client.post("/v1/chat/messages", json={"query": "Hi"}, headers=bearer(key))

    assert response.status_code >= 400
    assert response.json()["code"] == "not_configured"
    assert {"run_id", "conversation_id"} <= set(response.json())


def test_blocking_times_out_with_504_and_the_run_id(client: TestClient, fixed_key: tuple[dict, dict, dict]) -> None:
    _, _, key = fixed_key
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    never_runs = replace(services.chat, queue=type("Queue", (), {"enqueue": lambda self, run_id: None})())
    client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
        services, chat=never_runs, api_transport=replace(services.api_transport, blocking_timeout_seconds=1)
    )

    response = client.post("/v1/chat/messages", json={"query": "Hi"}, headers=bearer(key))

    assert (response.status_code, response.json()["code"]) == (504, "blocking_timeout")
    state = client.get(f"/v1/runs/{response.json()['run_id']}", headers=bearer(key))
    assert state.json()["status"] == "pending"


def test_each_key_has_its_own_message_limit(client: TestClient, fixed_key: tuple[dict, dict, dict]) -> None:
    _, deployment, key = fixed_key
    csrf = sign_in(client)
    client.put(
        f"/console/api/deployments/{deployment['id']}/rate-limits",
        json={"messages_per_api_key_per_minute": 1},
        headers=csrf,
    )
    client.cookies.clear()
    use_scripted_model(client, ["Hi"])

    assert client.post("/v1/chat/messages", json={"query": "Hi"}, headers=bearer(key)).status_code == 200
    second = client.post("/v1/chat/messages", json={"query": "Hi", "external_user_id": "x"}, headers=bearer(key))
    assert (second.status_code, second.json()["code"]) == (429, "rate_limited")


def test_key_settings_are_validated(client: TestClient, fixed_key: tuple[dict, dict, dict]) -> None:
    app, deployment, _ = fixed_key
    csrf = sign_in(client)
    url = f"/console/api/deployments/{deployment['id']}/api-keys"
    no_roles = client.post(url, json={"name": "x", "identity_mode": "fixed_roles", "role_ids": []}, headers=csrf)
    verified_with_roles = client.post(
        url,
        json={"name": "x", "identity_mode": "verified_user", "role_ids": [guest_role_id(client, app)]},
        headers=csrf,
    )
    widget = next(d for d in client.get(f"/console/api/apps/{app['id']}/deployments").json() if d["kind"] == "widget")
    on_widget = client.post(
        f"/console/api/deployments/{widget['id']}/api-keys",
        json={"name": "x", "identity_mode": "verified_user"},
        headers=csrf,
    )

    assert (no_roles.status_code, no_roles.json()["code"]) == (422, "invalid_api_key_settings")
    assert verified_with_roles.json()["code"] == "invalid_api_key_settings"
    assert (on_widget.status_code, on_widget.json()["code"]) == (422, "invalid_deployment_kind")
