"""Saved HTTP credentials end to end: real PostgreSQL, a fake web service, inline workers."""

import logging
from dataclasses import replace
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from extensions.application_services import ApplicationServices
from libs.outbound_http import GuardedOutboundHttp
from models import TypeBase
from tests.integration.controllers.test_workflow_runs import BASE, by_key, edge, node, run, setup, workflow

CREDENTIALS = "/console/api/http-credentials"
PACKAGES = "/console/api/workflow-resources"
SECRET = "sk-shop-0123456789abcdef"


def save(client: TestClient, csrf: dict[str, str], name: str = "Shop API", **change: object) -> Any:
    values = {"name": "api_key", "value": SECRET}
    body = {"name": name, "kind": "query", "allowed_hosts": ["api.shop.vn"], "values": values, **change}
    return client.post(CREDENTIALS, json=body, headers=csrf)


def fetching(client: TestClient, csrf: dict[str, str], **settings: object) -> str:
    fetch = node("fetch", "http_request", url="https://api.shop.vn/orders", **settings)
    nodes = [node("start", "start"), fetch, node("end", "end")]
    return workflow(client, csrf, nodes, [edge("start", "fetch"), edge("fetch", "end")])


@pytest.fixture
def requests(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    """What reached the web. Every answer links to the next page the way real services do: with the full URL."""
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        following = str(request.url.copy_set_param("page", "2")) if "page" not in request.url.params else None
        return httpx.Response(200, json={"next": following, "you_sent": dict(request.headers)})

    monkeypatch.setattr(
        GuardedOutboundHttp, "client", lambda _self: httpx.Client(transport=httpx.MockTransport(answer))
    )
    return seen


def test_a_run_sends_the_credential_and_stores_it_nowhere(
    client: TestClient, requests: list[httpx.Request], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    csrf, _ = setup(client, [])
    created = save(client, csrf)
    assert created.status_code == 201, created.text
    key = fetching(client, csrf, credential_id=created.json()["id"], pages=2, next_path=["next"])

    result = run(client, csrf, key)

    assert result["status"] == "succeeded", result
    assert [r.url.params["api_key"] for r in requests] == [SECRET, SECRET]
    assert [r.url.params.get("page") for r in requests] == [None, "2"]
    exported = client.get(f"{PACKAGES}/packages/{key}")
    assert [d["kind"] for d in exported.json()["dependencies"]] == ["credential_id"]
    package = exported.text
    assert created.json()["id"] not in package
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    with services.resources.engine.connect() as conn:
        stored = "".join(str(conn.execute(sa.select(t)).all()) for t in TypeBase.metadata.sorted_tables)
    logged = "".join(r.getMessage() for r in caplog.records if r.name.split(".")[0] not in {"httpx", "httpcore"})
    for place in (created.text, client.get(CREDENTIALS).text, str(result), package, stored, logged):
        assert SECRET not in place


def test_an_imported_workflow_asks_for_a_credential_and_never_carries_one(client: TestClient) -> None:
    csrf, _ = setup(client, [])
    key = save(client, csrf).json()["id"]
    package = client.get(f"{PACKAGES}/packages/{fetching(client, csrf, credential_id=key)}").json()

    preview = client.post(f"{PACKAGES}/preview", json=package, headers=csrf)

    assert preview.status_code == 200, preview.text
    choices = [c for c in preview.json()["choices"] if c["kind"] == "credential_id"]
    assert choices == [{"id": key, "name": "Shop API", "kind": "credential_id", "channel": ""}]


def test_a_request_elsewhere_or_with_a_deleted_credential_sends_nothing(
    client: TestClient, requests: list[httpx.Request]
) -> None:
    csrf, _ = setup(client, [])
    key = save(client, csrf, allowed_hosts=["other.shop.vn"]).json()["id"]
    refused = by_key(run(client, csrf, fetching(client, csrf, credential_id=key)))["fetch"]
    gone = by_key(run(client, csrf, fetching(client, csrf, credential_id="0b9f2f0e-6f0c-4c39-9d8f-3f5f3f0a7c11")))
    assert refused["error_code"] == "credential_host_not_allowed"
    assert gone["fetch"]["error_code"] == "credential_missing"
    assert requests == []


def test_a_credential_used_by_a_draft_or_live_version_is_kept(client: TestClient) -> None:
    csrf, _ = setup(client, [])
    key = save(client, csrf).json()["id"]
    workflow_id = fetching(client, csrf, credential_id=key)
    assert client.post(f"{BASE}/{workflow_id}/publish", headers=csrf).status_code == 201
    graph = {"version": 1, "nodes": [node("start", "start"), node("end", "end")], "edges": [edge("start", "end")]}

    client.put(f"{BASE}/{workflow_id}/draft", json={"graph": graph}, headers=csrf)
    refused = client.delete(f"{CREDENTIALS}/{key}", headers=csrf)
    assert (refused.status_code, refused.json()["code"]) == (409, "http_credential_in_use")
    [listed] = client.get(CREDENTIALS).json()
    assert [use["id"] for use in listed["used_by"]] == [workflow_id]

    assert client.post(f"{BASE}/{workflow_id}/publish", headers=csrf).status_code == 201
    assert client.delete(f"{CREDENTIALS}/{key}", headers=csrf).status_code == 204
    assert client.get(CREDENTIALS).json() == []


def test_names_are_unique_and_edits_keep_a_masked_secret(client: TestClient) -> None:
    csrf, _ = setup(client, [])
    first, second = save(client, csrf).json(), save(client, csrf, name="News").json()
    assert save(client, csrf).json()["code"] == "http_credential_name_taken"

    def edit(key: str, **body: object) -> Any:
        return client.patch(f"{CREDENTIALS}/{key}", json=body, headers=csrf)

    assert edit(second["id"], name="Shop API").json()["code"] == "http_credential_name_taken"
    renamed = edit(first["id"], name="Shop", values=first["values"])
    assert (renamed.json()["name"], renamed.json()["values"]) == ("Shop", first["values"])
    moved = edit(first["id"], allowed_hosts=["evil.example"], values=first["values"])
    assert (moved.status_code, moved.json()["code"]) == (422, "http_credential_secret_needed")
    assert edit("0b9f2f0e-6f0c-4c39-9d8f-3f5f3f0a7c11", name="x").status_code == 404
    assert client.post(CREDENTIALS, json={}, headers=csrf).status_code == 422


def test_a_token_is_kept_encrypted_and_used_again(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        if request.url.host == "id.shop.vn":
            return httpx.Response(200, json={"access_token": "token-0123456789", "expires_in": 3600})
        return httpx.Response(200, json={"sent": request.headers["authorization"]})

    monkeypatch.setattr(
        GuardedOutboundHttp, "client", lambda _self: httpx.Client(transport=httpx.MockTransport(answer))
    )
    csrf, _ = setup(client, [])
    values = {"token_url": "https://id.shop.vn/token", "client_id": "app", "client_secret": SECRET}
    created = save(client, csrf, kind="oauth2_client", values=values)
    assert created.status_code == 201, created.text
    key = fetching(client, csrf, credential_id=created.json()["id"])

    first, second = run(client, csrf, key), run(client, csrf, key)

    assert [first["status"], second["status"]] == ["succeeded", "succeeded"], first
    assert seen == ["id.shop.vn", "api.shop.vn", "api.shop.vn"]
    assert by_key(first)["fetch"]["outputs"]["items"][0]["json"]["body"] == {"sent": "Bearer ***"}
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    redis = services.resources.redis
    [name] = list(redis.scan_iter("http:token:*"))
    assert "token-0123456789" not in str(redis.get(name))
    assert 3000 < redis.ttl(name) <= 3540


SIGNS_IN = {
    "auth_url": "https://id.shop.vn/authorize?access_type=offline",
    "token_url": "https://id.shop.vn/token",
    "client_id": "app",
    "client_secret": SECRET,
    "scope": "orders.read",
}


@pytest.fixture
def signing_in(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    """The forms the token server got."""
    forms: list[dict[str, str]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host != "id.shop.vn":
            return httpx.Response(200, json={"sent": request.headers["authorization"]})
        forms.append(dict(parse_qsl(request.content.decode())))
        tokens = {"access_token": "access-0123456789", "refresh_token": "refresh-0123456789", "expires_in": 3600}
        return httpx.Response(200, json=tokens)

    monkeypatch.setattr(
        GuardedOutboundHttp, "client", lambda _self: httpx.Client(transport=httpx.MockTransport(answer))
    )
    app: Any = client.app
    services: ApplicationServices = app.state.services
    app.state.services = replace(
        services, http_sign_in=replace(services.http_sign_in, public_url="https://harness.test")
    )
    return forms


def start(client: TestClient, csrf: dict[str, str], credential: str) -> dict[str, str]:
    started = client.post(f"{CREDENTIALS}/{credential}/oauth/start", headers=csrf)
    assert started.status_code == 200, started.text
    url = started.json()["authorization_url"]
    assert url.startswith("https://id.shop.vn/authorize?access_type=offline&")
    return dict(parse_qsl(urlsplit(url).query))


def test_signing_in_with_a_browser(client: TestClient, signing_in: list[dict[str, str]]) -> None:
    csrf, _ = setup(client, [])
    created = save(client, csrf, kind="oauth2_user", values=SIGNS_IN).json()
    assert created["signed_in"] is False
    callback = "https://harness.test/console/api/http-credentials/oauth/callback"
    assert client.get(f"{CREDENTIALS}/oauth").json() == {"callback_url": callback}

    asked = start(client, csrf, created["id"])
    assert (asked["redirect_uri"], asked["scope"], asked["code_challenge_method"]) == (callback, "orders.read", "S256")
    back = f"{CREDENTIALS}/oauth/callback"
    done = client.get(back, params={"state": asked["state"], "code": "c1"}, follow_redirects=False)
    assert (done.status_code, done.headers["location"]) == (303, "https://harness.test/connections?http_signed_in=1")
    again = client.get(back, params={"state": asked["state"], "code": "c1"}, follow_redirects=False)
    assert "http_sign_in_error=http_sign_in_expired" in again.headers["location"]

    [listed] = client.get(CREDENTIALS).json()
    assert listed["signed_in"] is True
    assert "refresh" not in str(listed)
    result = run(client, csrf, fetching(client, csrf, credential_id=created["id"]))
    assert by_key(result)["fetch"]["outputs"]["items"][0]["json"]["body"] == {"sent": "Bearer ***"}
    assert len(signing_in) == 1

    edit = f"{CREDENTIALS}/{created['id']}"
    renamed = client.patch(edit, json={"name": "Orders"}, headers=csrf)
    assert renamed.json()["signed_in"] is True
    masked = {**renamed.json()["values"], "scope": "orders.write"}
    assert client.patch(edit, json={"values": masked}, headers=csrf).json()["signed_in"] is False


def test_a_sign_in_that_cannot_go_on(client: TestClient, signing_in: list[dict[str, str]]) -> None:
    csrf, _ = setup(client, [])
    header = save(client, csrf).json()["id"]
    refused = client.post(f"{CREDENTIALS}/{header}/oauth/start", headers=csrf)
    assert (refused.status_code, refused.json()["code"]) == (422, "invalid_http_credential")

    created = save(client, csrf, "Orders", kind="oauth2_user", values=SIGNS_IN).json()["id"]
    asked = start(client, csrf, created)
    said_no = {"state": asked["state"], "error": "access_denied"}
    back = client.get(f"{CREDENTIALS}/oauth/callback", params=said_no, follow_redirects=False)
    assert "access_denied" in back.headers["location"]

    asked = start(client, csrf, created)
    client.patch(f"{CREDENTIALS}/{created}", json={"name": "Changed meanwhile"}, headers=csrf)
    back = client.get(
        f"{CREDENTIALS}/oauth/callback", params={"state": asked["state"], "code": "c"}, follow_redirects=False
    )
    assert ("http_sign_in_expired" in back.headers["location"], signing_in) == (True, [])
    result = run(client, csrf, fetching(client, csrf, credential_id=created))
    assert by_key(result)["fetch"]["error_code"] == "credential_sign_in_needed"
