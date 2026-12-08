"""End-to-end integration tests for conversation history isolation and `/s/{code}` standalone deployments."""

from collections.abc import Iterator
from typing import cast
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from extensions.application_services import ApplicationServices
from libs.caller import ChatCaller, RoleId
from services.chat.contracts import ConversationId, NewRun, Owner
from tests.fakes.host_identity import AUDIENCE, ISSUER, HostIdentity, running_host

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "owner-password"}
HOST_ORIGIN = "https://host.example"


@pytest.fixture(scope="module")
def host() -> Iterator[HostIdentity]:
    with running_host() as identity:
        yield identity


def _seed_turn(
    services: ApplicationServices,
    caller: ChatCaller,
    *,
    role_id: str,
    title: str,
    query: str,
    existing_conversation_id: UUID | None = None,
) -> UUID:
    owner = Owner(
        workspace_id=caller.workspace_id,
        app_id=caller.app_id,
        deployment_id=caller.deployment_id,
        end_user_id=caller.end_user_id,
    )
    conv_id = (
        ConversationId(existing_conversation_id)
        if existing_conversation_id
        else services.chat.conversations.start_conversation(owner, caller.role, title=title)
    )
    services.chat.conversations.create_run(
        owner,
        conv_id,
        NewRun(
            role=caller.role,
            role_ids=(RoleId(UUID(role_id)),),
            query=query,
            variables={"user.role": caller.role},
        ),
    )
    return conv_id


def test_conversation_history_isolation_bumping_and_history_toggle(client: TestClient, host: HostIdentity) -> None:
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}
    app = client.post("/console/api/apps", json={"name": "Support"}, headers=csrf).json()
    guest = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": "guest"}, headers=csrf).json()
    staff = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": "staff"}, headers=csrf).json()
    client.put(
        f"/console/api/apps/{app['id']}",
        json={
            "name": "Support",
            "anonymous_enabled": True,
            "anonymous_role": "guest",
            "jwt_issuer": ISSUER,
            "jwt_audience": AUDIENCE,
            "jwks_url": host.jwks_url,
            "allowed_origins": [HOST_ORIGIN],
        },
        headers=csrf,
    )
    client.put(
        f"/console/api/apps/{app['id']}/deployments/console",
        json={"enabled": True, "owner_role_id": staff["id"], "admin_role_id": None},
        headers=csrf,
    )
    _ = guest

    # Mint sessions for User A on widget, User B on widget, and Owner on console deployment of the SAME app.
    console_session = client.post("/console/api/deployments/console/session", headers=csrf).json()
    client.cookies.clear()

    user_a = client.post(
        "/widget/api/session",
        json={"app_code": app["app_code"], "host_token": host.sign({"sub": "alice", "roles": ["staff"]})},
    ).json()
    user_b = client.post(
        "/widget/api/session",
        json={"app_code": app["app_code"], "host_token": host.sign({"sub": "bob", "roles": ["staff"]})},
    ).json()

    services: ApplicationServices = cast(FastAPI, client.app).state.services
    caller_a = services.widget.admit_token(user_a["token"])
    caller_console = services.widget.admit_token(console_session["token"])

    conv_a1 = str(_seed_turn(services, caller_a, role_id=staff["id"], title="Older topic", query="First question"))
    conv_a2 = str(_seed_turn(services, caller_a, role_id=staff["id"], title="Newer topic", query="Second question"))
    # Follow-up in conv_a1 bumps its updated_at above conv_a2!
    _seed_turn(
        services,
        caller_a,
        role_id=staff["id"],
        title="Older topic",
        query="Follow-up question",
        existing_conversation_id=UUID(conv_a1),
    )
    conv_console = str(
        _seed_turn(services, caller_console, role_id=staff["id"], title="Console secret", query="Internal question")
    )

    auth_a = {"Authorization": f"Bearer {user_a['token']}"}
    auth_b = {"Authorization": f"Bearer {user_b['token']}"}
    auth_console = {"Authorization": f"Bearer {console_session['token']}"}

    # User A sees [conv_a1, conv_a2] (conv_a1 bumped first) and never sees conv_console.
    list_a = client.get("/widget/api/conversations", headers=auth_a).json()
    assert [c["id"] for c in list_a] == [conv_a1, conv_a2]

    msgs_a1 = client.get(f"/widget/api/conversations/{conv_a1}/messages", headers=auth_a).json()
    assert [m["query"] for m in msgs_a1["messages"]] == ["First question", "Follow-up question"]

    # User B sees nothing and gets 404 trying to read or delete User A's conversation.
    assert client.get("/widget/api/conversations", headers=auth_b).json() == []
    assert client.get(f"/widget/api/conversations/{conv_a1}/messages", headers=auth_b).status_code == 404
    assert client.delete(f"/widget/api/conversations/{conv_a1}", headers=auth_b).status_code == 404

    # Console caller never reads User A's widget conversation, and User A never reads Console conversation.
    assert client.get(f"/widget/api/conversations/{conv_a1}/messages", headers=auth_console).status_code == 404
    assert client.get(f"/widget/api/conversations/{conv_console}/messages", headers=auth_a).status_code == 404

    # Deleting conv_a2 removes it for User A.
    assert client.delete(f"/widget/api/conversations/{conv_a2}", headers=auth_a).status_code == 204
    assert [c["id"] for c in client.get("/widget/api/conversations", headers=auth_a).json()] == [conv_a1]

    # Admin turns off history_enabled on widget deployment -> widget history endpoints refuse with 403.
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}
    client.put(
        f"/console/api/apps/{app['id']}",
        json={
            "name": "Support",
            "jwks_url": host.jwks_url,
            "jwt_issuer": ISSUER,
            "jwt_audience": AUDIENCE,
            "history_enabled": False,
        },
        headers=csrf,
    )
    disabled_res = client.get("/widget/api/conversations", headers=auth_a)
    assert (disabled_res.status_code, disabled_res.json()["code"]) == (403, "history_disabled")


def test_standalone_public_and_private_modes_end_to_end(client: TestClient) -> None:
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}
    app = client.post("/console/api/apps", json={"name": "Docs Bot"}, headers=csrf).json()
    public_role = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": "visitor"}, headers=csrf).json()
    owner_role = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": "internal"}, headers=csrf).json()
    client.post(
        "/console/api/members",
        json={"email": "admin2@example.com", "name": "Admin Two", "password": "admin2-password"},
        headers=csrf,
    )

    # 1. Public standalone mode
    pub_dep = client.put(
        f"/console/api/apps/{app['id']}/deployments/standalone",
        json={
            "enabled": True,
            "access_mode": "public",
            "anonymous_role_id": public_role["id"],
            "history_enabled": True,
        },
        headers=csrf,
    )
    assert pub_dep.status_code == 200, pub_dep.text
    code = pub_dep.json()["code"]

    meta = client.get(f"/widget/api/standalone/{code}").json()
    assert (meta["app_name"], meta["access_mode"], meta["history_enabled"]) == ("Docs Bot", "public", True)

    s1 = client.post(
        f"/widget/api/standalone/{code}/session", json={"session_id": "browser-xyz-4e8a9c3f-2d6b-8a1e-4f70-5f0e"}
    ).json()
    s1_again = client.post(
        f"/widget/api/standalone/{code}/session", json={"session_id": "browser-xyz-4e8a9c3f-2d6b-8a1e-4f70-5f0e"}
    ).json()
    assert s1["caller"]["role"] == "visitor"
    assert s1["caller"]["end_user_id"] == s1_again["caller"]["end_user_id"]
    visitor = {"Authorization": f"Bearer {s1['token']}"}
    assert client.get("/widget/api/conversations", headers=visitor).status_code == 200

    # Too short a session id is refused: it unlocks the visitor's history, so it must be unguessable.
    short = client.post(f"/widget/api/standalone/{code}/session", json={"session_id": "browser-xyz"})
    assert (short.status_code, short.json()["code"]) == (403, "anonymous_access_denied")

    # Disabling the page stops history for tokens issued before, without waiting for them to expire.
    client.put(
        f"/console/api/apps/{app['id']}/deployments/standalone",
        json={"enabled": False, "access_mode": "public", "anonymous_role_id": public_role["id"]},
        headers=csrf,
    )
    stale = client.get("/widget/api/conversations", headers=visitor)
    assert (stale.status_code, stale.json()["code"]) == (403, "history_disabled")

    # 2. Switch standalone page to Private mode (owner mapped, admin unmapped)
    priv_dep = client.put(
        f"/console/api/apps/{app['id']}/deployments/standalone",
        json={
            "enabled": True,
            "access_mode": "private",
            "owner_role_id": owner_role["id"],
            "admin_role_id": None,
            "history_enabled": True,
        },
        headers=csrf,
    )
    assert priv_dep.status_code == 200, priv_dep.text
    assert client.get(f"/widget/api/standalone/{code}").json()["access_mode"] == "private"

    # Public session endpoint refuses private standalone pages with 403.
    pub_attempt = client.post(
        f"/widget/api/standalone/{code}/session", json={"session_id": "browser-xyz-4e8a9c3f-2d6b-8a1e-4f70-5f0e"}
    )
    assert (pub_attempt.status_code, pub_attempt.json()["code"]) == (403, "anonymous_access_denied")

    # Signed-in owner receives mapped `internal` role and verified account attributes.
    owner_priv = client.post(f"/console/api/deployments/standalone/{code}/session", headers=csrf)
    assert owner_priv.status_code == 200, owner_priv.text
    assert owner_priv.json()["caller"]["roles"] == ["internal"]
    assert owner_priv.json()["caller"]["attributes"]["email"] == "owner@example.com"

    # Unauthenticated caller gets 401 (triggers `/sign-in?next=/s/{code}` on frontend).
    client.cookies.clear()
    assert client.post(f"/console/api/deployments/standalone/{code}/session").status_code == 401

    # Unmapped workspace `admin` gets 403 `standalone_role_not_mapped`.
    client.post("/console/api/login", json={"email": "admin2@example.com", "password": "admin2-password"})
    admin_csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}
    unmapped = client.post(f"/console/api/deployments/standalone/{code}/session", headers=admin_csrf)
    assert (unmapped.status_code, unmapped.json()["code"]) == (403, "standalone_role_not_mapped")
