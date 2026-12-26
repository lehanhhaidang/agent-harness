"""Widget admission end to end: real database, a local fake host serving its JWKS, no internet."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from tests.fakes.host_identity import AUDIENCE, ISSUER, HostIdentity, let_app_reach, running_host
from tests.integration.controllers.test_widget_chat import add_widget

HOST_ORIGIN = "https://host.example"

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "Owner-password1"}


@pytest.fixture(scope="module")
def host() -> Iterator[HostIdentity]:
    with running_host() as identity:
        yield identity


def configured_app(client: TestClient, host: HostIdentity, *, anonymous: bool = True) -> dict:
    """Create an app with host JWT settings and optional anonymous access."""
    let_app_reach(client, host)
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}
    app = client.post("/console/api/apps", json={"name": "Support"}, headers=csrf).json()
    widget = add_widget(
        client,
        csrf,
        app["id"],
        anonymous_enabled=anonymous,
        jwt_issuer=ISSUER,
        jwt_audience=AUDIENCE,
        jwks_url=host.jwks_url,
        allowed_origins=[HOST_ORIGIN],
    )
    client.cookies.clear()
    return app | {"app_code": widget["code"], "site_key": widget["site_key"], "widget_id": widget["id"]}


def test_signed_in_user_gets_a_widget_token_with_verified_claims(client: TestClient, host: HostIdentity) -> None:
    app = configured_app(client, host)
    host_token = host.sign({"sub": "user-42", "name": "An"})

    session = client.post("/widget/api/session", json={"app_code": app["app_code"], "host_token": host_token})

    assert session.status_code == 200, session.text
    body = session.json()
    assert body["caller"]["kind"] == "user"
    assert body["caller"]["attributes"] == {"id": "user-42", "name": "An"}
    me = client.get("/widget/api/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.json()["end_user_id"] == body["caller"]["end_user_id"]


def test_same_subject_maps_to_the_same_end_user(client: TestClient, host: HostIdentity) -> None:
    app = configured_app(client, host)

    def end_user_id() -> str:
        token = host.sign({"sub": "user-42"})
        response = client.post("/widget/api/session", json={"app_code": app["app_code"], "host_token": token})
        return response.json()["caller"]["end_user_id"]

    assert end_user_id() == end_user_id()


def test_bad_host_tokens_are_refused(client: TestClient, host: HostIdentity) -> None:
    app = configured_app(client, host)
    expired = host.sign({"sub": "u"}, expires_in=-120)

    stale = client.post("/widget/api/session", json={"app_code": app["app_code"], "host_token": expired})
    assert (stale.status_code, stale.json()["code"]) == (401, "invalid_host_token")


def test_anonymous_visitors_need_the_current_site_key(client: TestClient, host: HostIdentity) -> None:
    app = configured_app(client, host)
    request = {
        "app_code": app["app_code"],
        "site_key": app["site_key"],
        "session_id": "browser-1-5f0e2c7a-4b1d-4e8a-9c3f-2d6b",
        "origin": HOST_ORIGIN,
    }

    session = client.post("/widget/api/session/anonymous", json=request)
    assert session.status_code == 200, session.text
    assert session.json()["caller"]["kind"] == "anonymous"

    wrong_key = client.post("/widget/api/session/anonymous", json=request | {"site_key": "pk_wrong"})
    assert (wrong_key.status_code, wrong_key.json()["code"]) == (403, "anonymous_access_denied")

    elsewhere = client.post("/widget/api/session/anonymous", json=request | {"origin": "https://evil.example"})
    assert (elsewhere.status_code, elsewhere.json()["code"]) == (403, "origin_not_allowed")


def test_embed_settings_are_public(client: TestClient, host: HostIdentity) -> None:
    app = configured_app(client, host)

    settings = client.get(f"/widget/api/apps/{app['app_code']}")

    assert settings.status_code == 200, settings.text
    assert settings.json() == {
        "allowed_origins": [HOST_ORIGIN],
        "allow_same_origin": False,
        "anonymous_enabled": True,
        "host_sign_in": True,
        "console_sign_in": False,
        "history_enabled": True,
        "appearance": {
            "theme": "auto",
            "accent_color": None,
            "title": None,
            "subtitle": None,
            "welcome_message": None,
            "starter_prompts": [],
            "launcher_style": "pill",
            "launcher_label": None,
            "position": "right",
            "radius": "md",
        },
    }
    assert client.get("/widget/api/apps/nope").json()["code"] == "unknown_app"


def test_anonymous_access_off_unknown_app_and_missing_token(client: TestClient, host: HostIdentity) -> None:
    app = configured_app(client, host, anonymous=False)
    request = {
        "app_code": app["app_code"],
        "site_key": app["site_key"],
        "session_id": "browser-1-5f0e2c7a-4b1d-4e8a-9c3f-2d6b",
        "origin": HOST_ORIGIN,
    }

    assert client.post("/widget/api/session/anonymous", json=request).json()["code"] == "anonymous_access_denied"
    unknown = client.post("/widget/api/session/anonymous", json=request | {"app_code": "nope"})
    assert (unknown.status_code, unknown.json()["code"]) == (404, "unknown_app")
    assert client.get("/widget/api/me").json()["code"] == "invalid_widget_token"
