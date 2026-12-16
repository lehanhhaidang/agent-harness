"""Console deployment signing keys and the dry-run token inspector end to end."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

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


def _setup_app(client: TestClient) -> tuple[dict[str, str], dict[str, Any], dict[str, Any]]:
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}
    created = client.post("/console/api/apps", json={"name": "Support"}, headers=csrf)
    assert created.status_code == 201, created.text
    app = created.json()

    updated = client.put(
        f"/console/api/apps/{app['id']}",
        json={
            "name": "Support",
            "jwt_issuer": ISSUER,
            "jwt_audience": AUDIENCE,
            "allowed_origins": ["https://portal.acme.example"],
        },
        headers=csrf,
    )
    assert updated.status_code == 200, updated.text
    deployments = client.get(f"/console/api/apps/{app['id']}/deployments").json()
    assert len(deployments) == 1
    return csrf, updated.json(), deployments[0]


def test_signing_key_lifecycle_rotation_dedup_and_limits(client: TestClient) -> None:
    csrf, app, dep = _setup_app(client)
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

    t1 = _sign(k1_priv, k1_body["kid"], {"sub": "u-1"})
    t2 = _sign(k2_priv, k2_body["kid"], {"sub": "u-2"})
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


def test_dry_run_token_inspector_writes_nothing(client: TestClient, migrated_engine: Engine) -> None:
    csrf, app, dep = _setup_app(client)
    dep_id = dep["id"]
    priv, pub_jwk = _keypair()
    key = client.post(
        f"/console/api/deployments/{dep_id}/signing-keys",
        json={"label": "Keycloak", "public_jwk": pub_jwk},
        headers=csrf,
    ).json()
    valid_token = _sign(priv, key["kid"], {"sub": "dry-run-user", "name": "Minh"})

    inspected = client.post(
        f"/console/api/deployments/{dep_id}/verify-token",
        json={"token": valid_token},
        headers=csrf,
    )

    assert inspected.status_code == 200, inspected.text
    report = inspected.json()
    assert (report["valid"], report["failure_reason"], report["key_source"]) == (True, None, "signing_key")
    assert (report["subject"], report["attributes"]) == ("dry-run-user", {"name": "Minh"})
    with migrated_engine.connect() as conn:
        assert conn.execute(sa.text("SELECT count(*) FROM end_users")).scalar_one() == 0

    admitted = client.post("/widget/api/session", json={"app_code": app["app_code"], "host_token": valid_token})
    assert admitted.status_code == 200, admitted.text
    assert admitted.json()["caller"]["attributes"]["name"] == "Minh"
