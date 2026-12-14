"""Console deployment signing keys, explicit role mappings, and dry-run token inspector end to end."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
import sqlalchemy as sa
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from jwt.algorithms import ECAlgorithm
from sqlalchemy import Engine

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "owner-password"}
ISSUER = "https://portal.acme.example"
AUDIENCE = "harness-chat"


def _keypair() -> tuple[ec.EllipticCurvePrivateKey, dict[str, Any]]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_jwk = json.loads(ECAlgorithm.to_jwk(private_key.public_key()))
    return private_key, {**public_jwk, "ext": True, "key_ops": ["verify"]}


def _sign(
    private_key: ec.EllipticCurvePrivateKey,
    kid: str,
    claims: dict[str, Any],
    *,
    expires_in: int = 300,
) -> str:
    now = datetime.now(UTC)
    payload = {"iss": ISSUER, "aud": AUDIENCE, "iat": now, "exp": now + timedelta(seconds=expires_in), **claims}
    return jwt.encode(payload, private_key, algorithm="ES256", headers={"kid": kid})


def _setup_app(
    client: TestClient,
    *,
    roles_claim: str = "roles",
) -> tuple[dict[str, str], dict[str, Any], dict[str, Any], dict[str, str]]:
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}
    created = client.post("/console/api/apps", json={"name": "Support"}, headers=csrf)
    assert created.status_code == 201, created.text
    app = created.json()

    role_ids: dict[str, str] = {}
    for role_name in ("admin", "employee"):
        res = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": role_name}, headers=csrf)
        assert res.status_code == 201, res.text
        role_ids[role_name] = res.json()["id"]

    updated = client.put(
        f"/console/api/apps/{app['id']}",
        json={
            "name": "Support",
            "jwt_issuer": ISSUER,
            "jwt_audience": AUDIENCE,
            "roles_claim": roles_claim,
            "allowed_origins": ["https://portal.acme.example"],
        },
        headers=csrf,
    )
    assert updated.status_code == 200, updated.text
    deployments = client.get(f"/console/api/apps/{app['id']}/deployments").json()
    assert len(deployments) == 1
    return csrf, updated.json(), deployments[0], role_ids


def test_signing_key_lifecycle_rotation_dedup_and_limits(client: TestClient) -> None:
    csrf, app, dep, _ = _setup_app(client, roles_claim="https://acme.example/claims/roles")
    dep_id = dep["id"]

    assert client.get(f"/widget/api/apps/{app['app_code']}").json()["host_sign_in"] is False

    # Reject private key material ("d") with 422.
    leaked_priv = ec.generate_private_key(ec.SECP256R1())
    bad = client.post(
        f"/console/api/deployments/{dep_id}/signing-keys",
        json={"label": "Leaked", "public_jwk": json.loads(ECAlgorithm.to_jwk(leaked_priv))},
        headers=csrf,
    )
    assert (bad.status_code, bad.json()["code"]) == (422, "invalid_signing_key")

    # Register K1 and K2 for zero-downtime key rotation.
    k1_priv, k1_jwk = _keypair()
    k2_priv, k2_jwk = _keypair()
    k1 = client.post(
        f"/console/api/deployments/{dep_id}/signing-keys",
        json={"label": "Primary", "public_jwk": k1_jwk},
        headers=csrf,
    )
    assert k1.status_code == 201, k1.text
    k1_body = k1.json()
    assert k1_body["kid"].startswith("key_")
    assert client.get(f"/widget/api/apps/{app['app_code']}").json()["host_sign_in"] is True

    # Duplicate public key (same RFC 7638 thumbprint) is rejected with 409.
    dup = client.post(
        f"/console/api/deployments/{dep_id}/signing-keys",
        json={"label": "Duplicate", "public_jwk": k1_jwk},
        headers=csrf,
    )
    assert (dup.status_code, dup.json()["code"]) == (409, "signing_key_conflict")

    k2_body = client.post(
        f"/console/api/deployments/{dep_id}/signing-keys",
        json={"label": "Standby", "public_jwk": k2_jwk},
        headers=csrf,
    ).json()

    t1 = _sign(k1_priv, k1_body["kid"], {"sub": "u-1", "https://acme.example/claims/roles": ["  EMPLOYEE "]})
    t2 = _sign(k2_priv, k2_body["kid"], {"sub": "u-2", "https://acme.example/claims/roles": ["EMPLOYEE"]})
    assert client.post("/widget/api/session", json={"app_code": app["app_code"], "host_token": t1}).status_code == 200
    assert client.post("/widget/api/session", json={"app_code": app["app_code"], "host_token": t2}).status_code == 200

    # Enforce operator ceiling (default 5 active keys per deployment).
    for idx in range(3):
        _, extra_jwk = _keypair()
        res = client.post(
            f"/console/api/deployments/{dep_id}/signing-keys",
            json={"label": f"Extra {idx}", "public_jwk": extra_jwk},
            headers=csrf,
        )
        assert res.status_code == 201, res.text
    _, sixth_jwk = _keypair()
    over_limit = client.post(
        f"/console/api/deployments/{dep_id}/signing-keys",
        json={"label": "Sixth", "public_jwk": sixth_jwk},
        headers=csrf,
    )
    assert (over_limit.status_code, over_limit.json()["code"]) == (422, "signing_key_limit_reached")

    # Delete K1: T1 fails immediately, while T2 keeps working.
    deleted = client.delete(f"/console/api/deployments/{dep_id}/signing-keys/{k1_body['id']}", headers=csrf)
    assert deleted.status_code == 204
    assert client.post("/widget/api/session", json={"app_code": app["app_code"], "host_token": t1}).status_code == 401
    assert client.post("/widget/api/session", json={"app_code": app["app_code"], "host_token": t2}).status_code == 200


def test_explicit_role_mapping_cascade_and_dry_run_token_inspector(client: TestClient, migrated_engine: Engine) -> None:
    csrf, app, dep, role_ids = _setup_app(client, roles_claim="realm_access.roles")
    dep_id = dep["id"]
    priv, pub_jwk = _keypair()
    key = client.post(
        f"/console/api/deployments/{dep_id}/signing-keys",
        json={"label": "Keycloak", "public_jwk": pub_jwk},
        headers=csrf,
    ).json()

    # Reject unknown role_id and duplicate normalized external_role.
    bad_role = client.put(
        f"/console/api/deployments/{dep_id}/role-mapping",
        json={"role_match_mode": "explicit", "mappings": [{"external_role": "staff", "role_id": str(uuid4())}]},
        headers=csrf,
    )
    assert (bad_role.status_code, bad_role.json()["code"]) == (422, "unknown_roles")

    dup_ext = client.put(
        f"/console/api/deployments/{dep_id}/role-mapping",
        json={
            "role_match_mode": "explicit",
            "mappings": [
                {"external_role": "Role_Staff", "role_id": role_ids["employee"]},
                {"external_role": "  role_staff ", "role_id": role_ids["admin"]},
            ],
        },
        headers=csrf,
    )
    assert (dup_ext.status_code, dup_ext.json()["code"]) == (422, "invalid_role_mapping")

    # Configure explicit mapping: "Role_Staff" and integer 10 -> employee; "admin" is intentionally unmapped.
    mapped = client.put(
        f"/console/api/deployments/{dep_id}/role-mapping",
        json={
            "role_match_mode": "explicit",
            "mappings": [
                {"external_role": "  Role_Staff ", "role_id": role_ids["employee"]},
                {"external_role": "10", "role_id": role_ids["employee"]},
            ],
        },
        headers=csrf,
    )
    assert mapped.status_code == 200, mapped.text
    assert mapped.json()["role_match_mode"] == "explicit"

    # Dry-run inspect before publishing prompt: valid=True, prompt_published=False, zero end_users written!
    valid_token = _sign(
        priv,
        key["kid"],
        {"sub": "dry-run-user", "name": "Minh", "realm_access": {"roles": ["admin", "ROLE_STAFF", 10]}},
    )
    inspected = client.post(
        f"/console/api/deployments/{dep_id}/verify-token",
        json={"token": valid_token},
        headers=csrf,
    )
    assert inspected.status_code == 200, inspected.text
    report = inspected.json()
    assert (report["valid"], report["failure_reason"], report["key_source"]) == (True, None, "signing_key")
    assert report["raw_roles"] == ["admin", "role_staff", "10"]
    assert report["matched_roles"] == [{"id": role_ids["employee"], "name": "employee", "prompt_published": False}]
    assert report["unmatched_roles"] == ["admin"]

    with migrated_engine.connect() as conn:
        assert conn.execute(sa.text("SELECT count(*) FROM end_users")).scalar_one() == 0

    # Publish employee prompt -> prompt_published flips to True.
    prompt_base = f"/console/api/apps/roles/{role_ids['employee']}/prompt"
    client.put(f"{prompt_base}/draft", json={"content": "You assist employees."}, headers=csrf)
    client.post(f"{prompt_base}/publish", headers=csrf)
    after_publish = client.post(
        f"/console/api/deployments/{dep_id}/verify-token",
        json={"token": valid_token},
        headers=csrf,
    ).json()
    assert after_publish["matched_roles"][0]["prompt_published"] is True

    # Admission in explicit mode ignores colliding unmapped "admin" role.
    admin_only = _sign(priv, key["kid"], {"sub": "u-admin", "realm_access": {"roles": ["admin"]}})
    refused = client.post("/widget/api/session", json={"app_code": app["app_code"], "host_token": admin_only})
    assert (refused.status_code, refused.json()["code"]) == (403, "no_allowed_role")

    admitted = client.post("/widget/api/session", json={"app_code": app["app_code"], "host_token": valid_token})
    assert admitted.status_code == 200, admitted.text
    assert admitted.json()["caller"]["roles"] == ["employee"]

    # Deleting employee role cascades its deployment_role_mappings rows.
    assert client.delete(f"/console/api/apps/roles/{role_ids['employee']}", headers=csrf).status_code == 204
    refreshed = client.get(f"/console/api/apps/{app['id']}/deployments").json()[0]
    assert refreshed["role_mappings"] == []


def test_console_deployment_switching_role_isolation_and_session_exchange(
    client: TestClient, migrated_engine: Engine
) -> None:
    csrf, app_a, _, role_ids_a = _setup_app(client)

    # Unauthenticated callers cannot read active console deployment or mint console sessions.
    anon_cookies = dict(client.cookies)
    client.cookies.clear()
    assert client.get("/console/api/deployments/console/active").status_code == 401
    assert client.post("/console/api/deployments/console/session").status_code == 401
    for k, v in anon_cookies.items():
        client.cookies.set(k, v)

    # Initially no console deployment is enabled.
    assert client.get("/console/api/deployments/console/active").json() == {"deployment": None}

    # Enabling without any mapped workspace role fails with 422.
    invalid = client.put(
        f"/console/api/apps/{app_a['id']}/deployments/console",
        json={"enabled": True, "owner_role_id": None, "admin_role_id": None},
        headers=csrf,
    )
    assert (invalid.status_code, invalid.json()["code"]) == (422, "invalid_role_mapping")

    # Configure App A console deployment: owner -> admin role, admin -> employee role.
    dep_a = client.put(
        f"/console/api/apps/{app_a['id']}/deployments/console",
        json={
            "enabled": True,
            "owner_role_id": role_ids_a["admin"],
            "admin_role_id": role_ids_a["employee"],
        },
        headers=csrf,
    )
    assert dep_a.status_code == 200, dep_a.text
    dep_a_body = dep_a.json()

    # Public embed settings allow same-origin framing ('self'), while public /widget/api/session* refuses console codes.
    embed_settings = client.get(f"/widget/api/apps/{dep_a_body['code']}").json()
    assert (embed_settings["allow_same_origin"], embed_settings["console_sign_in"]) == (True, True)
    assert (
        client.post(
            "/widget/api/session",
            json={"app_code": dep_a_body["code"], "host_token": "x"},
        ).status_code
        == 404
    )

    # Owner gets `admin` app role and verified `name` / `email` attributes, linked to `accounts.id`.
    owner_session = client.post("/console/api/deployments/console/session", headers=csrf)
    assert owner_session.status_code == 200, owner_session.text
    owner_caller = owner_session.json()["caller"]
    assert owner_caller["roles"] == ["admin"]
    assert owner_caller["attributes"]["name"] == "Owner"
    assert owner_caller["attributes"]["email"] == "owner@example.com"

    with migrated_engine.connect() as conn:
        linked_account_id = conn.execute(
            sa.text("SELECT account_id FROM end_users WHERE id = :id"),
            {"id": owner_caller["end_user_id"]},
        ).scalar_one()
        assert str(linked_account_id) == owner_caller["attributes"]["id"]

    # Add a workspace `admin` member and sign in as them -> receives `employee` role on App A.
    added_admin = client.post(
        "/console/api/members",
        json={"email": "staff@example.com", "name": "Staff Admin", "password": "staff-password"},
        headers=csrf,
    )
    assert added_admin.status_code == 201, added_admin.text

    # Create App B and enable its console deployment ONLY for `owner` (`admin_role_id = None`).
    app_b = client.post("/console/api/apps", json={"name": "Ops Assistant"}, headers=csrf).json()
    ops_role = client.post(f"/console/api/apps/{app_b['id']}/roles", json={"name": "ops_owner"}, headers=csrf).json()
    dep_b = client.put(
        f"/console/api/apps/{app_b['id']}/deployments/console",
        json={"enabled": True, "owner_role_id": ops_role["id"], "admin_role_id": None},
        headers=csrf,
    ).json()

    # App A's console deployment was automatically switched off, and active console switched to App B.
    app_a_console = [
        d for d in client.get(f"/console/api/apps/{app_a['id']}/deployments").json() if d["kind"] == "console"
    ][0]
    assert app_a_console["enabled"] is False
    active_owner = client.get("/console/api/deployments/console/active").json()["deployment"]
    assert (active_owner["id"], active_owner["app_id"], active_owner["role"]) == (
        dep_b["id"],
        app_b["id"],
        "ops_owner",
    )

    # Sign in as workspace `admin`: active console returns null (unmapped) and session endpoint refuses with 403.
    client.cookies.clear()
    client.post("/console/api/login", json={"email": "staff@example.com", "password": "staff-password"})
    admin_csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}
    assert client.get("/console/api/deployments/console/active").json() == {"deployment": None}
    denied = client.post("/console/api/deployments/console/session", headers=admin_csrf)
    assert (denied.status_code, denied.json()["code"]) == (403, "console_role_not_mapped")
