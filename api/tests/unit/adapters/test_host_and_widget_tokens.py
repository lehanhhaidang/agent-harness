"""Host token verification and widget tokens, including the attacks the design must stop."""

import base64
import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from jwt import PyJWKClient
from jwt.algorithms import ECAlgorithm
from jwt.exceptions import PyJWKClientConnectionError

from adapters.auth.host_tokens import JWKS_FAILURE_BACKOFF_SECONDS, CompositeHostTokenVerifier, JwksHostTokenVerifier
from adapters.auth.signing_keys import PyJwkSigningKeyValidator
from adapters.auth.widget_tokens import JwtWidgetTokenCodec
from enums.deployments import TokenFailureReason
from libs.caller import AnonymousCaller, AppId, DeploymentId, EndUserCaller, EndUserId, RoleId, WorkspaceId
from services.widget.contracts import InvalidHostTokenError, InvalidWidgetTokenError, PublicApp
from tests.fakes.host_identity import AUDIENCE, ISSUER, HostIdentity, running_host


@pytest.fixture(scope="module")
def host() -> Iterator[HostIdentity]:
    with running_host() as identity:
        yield identity


def app(host: HostIdentity, **overrides: Any) -> PublicApp:
    base = PublicApp(
        workspace_id=WorkspaceId(uuid4()),
        app_id=AppId(uuid4()),
        deployment_id=DeploymentId(uuid4()),
        site_key="pk_x",
        role_ids={"customer": RoleId(uuid4())},
        anonymous_enabled=False,
        anonymous_role=None,
        jwt_issuer=ISSUER,
        jwt_audience=AUDIENCE,
        jwks_url=host.jwks_url,
        roles_claim="roles",
    )
    return replace(base, **overrides)


def unsigned(header: dict, payload: dict) -> str:
    def part(data: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()

    return f"{part(header)}.{part(payload)}."


def test_valid_token_yields_subject_roles_and_attributes(host: HostIdentity) -> None:
    token = host.sign({"sub": "u-1", "roles": ["customer", "vip"], "name": "An", "admin": True})

    claims = JwksHostTokenVerifier().verify(token, app(host))

    assert (claims.subject, claims.roles, dict(claims.attributes)) == ("u-1", ("customer", "vip"), {"name": "An"})


def test_roles_claim_can_be_a_space_or_comma_separated_string(host: HostIdentity) -> None:
    token = host.sign({"sub": "u-1", "groups": "customer, staff"})

    claims = JwksHostTokenVerifier().verify(token, app(host, roles_claim="groups"))

    assert claims.roles == ("customer", "staff")


@pytest.mark.parametrize(
    "case",
    ["expired", "wrong_issuer", "wrong_audience", "unknown_kid", "no_subject", "alg_none", "hs256_confusion"],
)
def test_bad_host_tokens_are_rejected(host: HostIdentity, case: str) -> None:
    tokens = {
        "expired": lambda: host.sign({"sub": "u"}, expires_in=-120),
        "wrong_issuer": lambda: host.sign({"sub": "u", "iss": "https://evil.example"}),
        "wrong_audience": lambda: host.sign({"sub": "u", "aud": "someone-else"}),
        "unknown_kid": lambda: host.sign({"sub": "u"}, kid="other-key"),
        "no_subject": lambda: host.sign({"roles": ["customer"]}),
        "alg_none": lambda: unsigned({"alg": "none", "kid": "host-key-1"}, {"sub": "u", "exp": 4102444800}),
        "hs256_confusion": lambda: jwt.encode(
            {"sub": "u", "iss": ISSUER, "aud": AUDIENCE, "exp": datetime.now(UTC) + timedelta(minutes=5)},
            "public-key-used-as-hmac-secret-0123456789",
            algorithm="HS256",
            headers={"kid": "host-key-1"},
        ),
    }

    with pytest.raises(InvalidHostTokenError):
        JwksHostTokenVerifier().verify(tokens[case](), app(host))


def test_token_signed_by_another_key_with_the_same_kid_is_rejected(host: HostIdentity) -> None:
    forged = HostIdentity(private_key=ec.generate_private_key(ec.SECP256R1()), jwks_url=host.jwks_url)

    with pytest.raises(InvalidHostTokenError):
        JwksHostTokenVerifier().verify(forged.sign({"sub": "u"}), app(host))


def test_composite_verifier_checks_static_keys_before_jwks_fallback(host: HostIdentity) -> None:
    k1_priv = ec.generate_private_key(ec.SECP256R1())
    k2_priv = ec.generate_private_key(ec.SECP256R1())
    k1 = PyJwkSigningKeyValidator(lambda: "key_static000001").validate(
        json.loads(ECAlgorithm.to_jwk(k1_priv.public_key()))
    )
    k2 = PyJwkSigningKeyValidator(lambda: "key_static000002").validate(
        json.loads(ECAlgorithm.to_jwk(k2_priv.public_key()))
    )
    static_only_app = app(host, jwks_url=None, signing_keys={k1.kid: k1.public_jwk, k2.kid: k2.public_jwk})
    hybrid_app = app(host, signing_keys={k1.kid: k1.public_jwk})
    exp = datetime.now(UTC) + timedelta(minutes=5)

    t1 = jwt.encode(
        {"sub": "u-k1", "iss": ISSUER, "aud": AUDIENCE, "exp": exp, "roles": ["  CUSTOMER ", 99]},
        k1_priv,
        algorithm="ES256",
        headers={"kid": k1.kid},
    )
    t2 = jwt.encode(
        {"sub": "u-k2", "iss": ISSUER, "aud": AUDIENCE, "exp": exp, "roles": "CUSTOMER"},
        k2_priv,
        algorithm="ES256",
        headers={"kid": k2.kid},
    )
    t_oidc = host.sign({"sub": "u-oidc", "roles": ["customer"]})

    verifier = CompositeHostTokenVerifier()
    assert verifier.verify(t1, static_only_app).roles == ("customer", "99")
    assert verifier.verify(t2, static_only_app).subject == "u-k2"
    assert verifier.verify(t_oidc, hybrid_app).subject == "u-oidc"

    # Signing with k2 while claiming k1.kid must fail immediately even when jwks_url is configured.
    mismatched = jwt.encode(
        {"sub": "u", "iss": ISSUER, "aud": AUDIENCE, "exp": exp},
        k2_priv,
        algorithm="ES256",
        headers={"kid": k1.kid},
    )
    missing_kid = jwt.encode({"sub": "u", "iss": ISSUER, "aud": AUDIENCE, "exp": exp}, k1_priv, algorithm="ES256")
    with pytest.raises(InvalidHostTokenError):
        verifier.verify(mismatched, hybrid_app)
    with pytest.raises(InvalidHostTokenError):
        verifier.verify(missing_kid, static_only_app)


# ---------- widget tokens ----------


def codec(ttl: int = 60) -> JwtWidgetTokenCodec:
    return JwtWidgetTokenCodec(b"k" * 32, ttl, lambda: datetime.now(UTC))


def test_widget_tokens_round_trip_both_caller_kinds() -> None:
    ids = {
        "workspace_id": WorkspaceId(uuid4()),
        "app_id": AppId(uuid4()),
        "deployment_id": DeploymentId(uuid4()),
        "end_user_id": EndUserId(uuid4()),
    }
    user = EndUserCaller(
        **ids, roles=("customer", "vip"), role_ids=(RoleId(uuid4()), RoleId(uuid4())), attributes={"name": "An"}
    )
    anonymous = AnonymousCaller(**ids, role="guest", role_id=RoleId(uuid4()))

    assert codec().decode(codec().issue(user)) == user
    assert codec().decode(codec().issue(anonymous)) == anonymous


def test_expired_tampered_or_pre_deployment_widget_tokens_are_rejected() -> None:
    caller = AnonymousCaller(
        workspace_id=WorkspaceId(uuid4()),
        app_id=AppId(uuid4()),
        deployment_id=DeploymentId(uuid4()),
        end_user_id=EndUserId(uuid4()),
        role="guest",
        role_id=RoleId(uuid4()),
    )
    token = codec().issue(caller)
    other_key = JwtWidgetTokenCodec(b"o" * 32, 60, lambda: datetime.now(UTC))
    legacy_without_dep = jwt.encode(
        {
            "iss": "agent-harness",
            "typ": "widget",
            "sub": str(caller.end_user_id),
            "wid": str(caller.workspace_id),
            "app": str(caller.app_id),
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
            "kind": "anonymous",
            "roles": ["guest"],
            "rids": [str(caller.role_id)],
        },
        b"k" * 32,
        algorithm="HS256",
    )

    with pytest.raises(InvalidWidgetTokenError):
        codec(ttl=-120).decode(codec(ttl=-120).issue(caller))
    with pytest.raises(InvalidWidgetTokenError):
        other_key.decode(token)
    with pytest.raises(InvalidWidgetTokenError):
        codec().decode(legacy_without_dep)


def test_unreachable_jwks_url_is_skipped_for_a_while(host: HostIdentity, monkeypatch: pytest.MonkeyPatch) -> None:

    fetches: list[str] = []

    def unreachable(self: PyJWKClient) -> Any:
        fetches.append(self.uri)
        raise PyJWKClientConnectionError("down")

    monkeypatch.setattr(PyJWKClient, "fetch_data", unreachable)
    now = [1000.0]
    verifier = CompositeHostTokenVerifier(monotonic=lambda: now[0])
    token = host.sign({"sub": "u-1", "roles": ["customer"]})

    def check() -> Any:
        return verifier.check_signature(token, signing_keys={}, jwks_url="http://jwks.invalid/keys")

    assert [check().reason for _ in range(3)] == [TokenFailureReason.JWKS_UNREACHABLE] * 3
    assert len(fetches) == 1

    now[0] += JWKS_FAILURE_BACKOFF_SECONDS + 1
    assert check().reason is TokenFailureReason.JWKS_UNREACHABLE
    assert len(fetches) == 2
