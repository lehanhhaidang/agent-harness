"""Verify host-signed JWTs (ES256) against static deployment signing keys and optional JWKS URLs.

The algorithm is pinned to ES256 and the token header's `kid` is required. Static signing keys
configured on the deployment are checked in memory first; `jwks_url` is queried only when configured
and `kid` is not among the static keys. The raw `EllipticCurvePublicKey` is passed to `jwt.decode`
with `algorithms=["ES256"]` (avoiding `PyJWK` algorithm-binding pitfalls such as CVE-2026-48523).
"""

import json
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric.ec import EllipticCurvePublicKey
from jwt import PyJWKClient
from jwt.algorithms import ECAlgorithm
from jwt.exceptions import PyJWKClientConnectionError, PyJWKClientError

from domain.deployments.roles import extract_role_claims
from enums.deployments import KeySource, TokenFailureReason
from services.deployments.contracts import (
    SignatureCheckResult,
    SignatureFailed,
    SignatureVerified,
    TokenHeaderInfo,
)
from services.widget.contracts import HostClaims, InvalidHostTokenError, PublicApp

ALGORITHMS = ["ES256"]
LEEWAY_SECONDS = 30
JWKS_CACHE_SECONDS = 300
JWKS_TIMEOUT_SECONDS = 5
# After the JWKS URL fails to answer, skip it for this long. PyJWKClient already limits refetches on an
# unknown `kid` while the URL answers, but retries a failing URL on every request, each holding its lock
# for up to the timeout, so anonymous traffic could tie up the API's threads.
JWKS_FAILURE_BACKOFF_SECONDS = 30
ATTRIBUTE_CLAIMS = ("name", "email")


def extract_user_attributes(payload: Mapping[str, Any]) -> dict[str, str]:
    return {name: payload[name] for name in ATTRIBUTE_CLAIMS if isinstance(payload.get(name), str)}


def _str_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _load_ec_public_key(jwk: Mapping[str, str]) -> EllipticCurvePublicKey:
    key = ECAlgorithm.from_jwk(json.dumps(dict(jwk)))
    if not isinstance(key, EllipticCurvePublicKey):
        raise ValueError("Expected an EC public key.")
    return key


def _parse_header(
    token: str,
    *,
    has_keys: bool,
) -> TokenHeaderInfo | SignatureFailed:
    try:
        raw_header = jwt.get_unverified_header(token)
    except jwt.PyJWTError:
        return SignatureFailed(kind="failed", reason=TokenFailureReason.MALFORMED_TOKEN, header=None)
    header = TokenHeaderInfo(alg=_str_or_none(raw_header.get("alg")), kid=_str_or_none(raw_header.get("kid")))
    if not has_keys:
        return SignatureFailed(kind="failed", reason=TokenFailureReason.HOST_AUTH_NOT_CONFIGURED, header=header)
    if header.alg != "ES256":
        return SignatureFailed(kind="failed", reason=TokenFailureReason.WRONG_ALGORITHM, header=header)
    if header.kid is None:
        return SignatureFailed(kind="failed", reason=TokenFailureReason.MISSING_KID, header=header)
    return header


class CompositeHostTokenVerifier:
    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._clients: dict[str, PyJWKClient] = {}
        self._failed_at: dict[str, float] = {}
        self._lock = threading.Lock()
        self._monotonic = monotonic

    def verify(self, token: str, app: PublicApp) -> HostClaims:
        header = _parse_header(token, has_keys=app.has_host_auth)
        if isinstance(header, SignatureFailed):
            raise InvalidHostTokenError
        resolved = self._lookup_key(token, header, signing_keys=app.signing_keys, jwks_url=app.jwks_url)
        if isinstance(resolved, SignatureFailed):
            raise InvalidHostTokenError
        _, public_key = resolved
        try:
            payload = jwt.decode(
                token,
                public_key,
                algorithms=ALGORITHMS,
                issuer=app.jwt_issuer,
                audience=app.jwt_audience,
                leeway=LEEWAY_SECONDS,
                options={"require": ["exp", "sub"], "verify_aud": app.jwt_audience is not None},
            )
        except (jwt.PyJWTError, ValueError) as error:
            raise InvalidHostTokenError from error
        subject = payload.get("sub")
        if not isinstance(subject, str) or not subject:
            raise InvalidHostTokenError
        return HostClaims(
            subject=subject,
            roles=extract_role_claims(payload, app.roles_claim),
            attributes=extract_user_attributes(payload),
        )

    def check_signature(
        self,
        token: str,
        *,
        signing_keys: Mapping[str, Mapping[str, str]],
        jwks_url: str | None,
    ) -> SignatureCheckResult:
        header = _parse_header(token, has_keys=bool(signing_keys or jwks_url))
        if isinstance(header, SignatureFailed):
            return header
        resolved = self._lookup_key(token, header, signing_keys=signing_keys, jwks_url=jwks_url)
        if isinstance(resolved, SignatureFailed):
            return resolved
        source, public_key = resolved
        try:
            payload = jwt.decode(
                token,
                public_key,
                algorithms=ALGORITHMS,
                options={
                    "verify_signature": True,
                    "verify_exp": False,
                    "verify_nbf": False,
                    "verify_iat": False,
                    "verify_aud": False,
                    "verify_iss": False,
                },
            )
        except jwt.InvalidSignatureError:
            return SignatureFailed(
                kind="failed", reason=TokenFailureReason.INVALID_SIGNATURE, header=header, key_source=source
            )
        except (jwt.PyJWTError, ValueError):
            return SignatureFailed(
                kind="failed", reason=TokenFailureReason.MALFORMED_TOKEN, header=header, key_source=source
            )
        return SignatureVerified(kind="verified", header=header, key_source=source, payload=payload)

    def _lookup_key(
        self,
        token: str,
        header: TokenHeaderInfo,
        *,
        signing_keys: Mapping[str, Mapping[str, str]],
        jwks_url: str | None,
    ) -> tuple[KeySource, EllipticCurvePublicKey] | SignatureFailed:
        assert header.kid is not None
        static_jwk = signing_keys.get(header.kid)
        if static_jwk is not None:
            try:
                return (KeySource.SIGNING_KEY, _load_ec_public_key(static_jwk))
            except (jwt.PyJWTError, ValueError, TypeError):
                return SignatureFailed(
                    kind="failed",
                    reason=TokenFailureReason.INVALID_SIGNATURE,
                    header=header,
                    key_source=KeySource.SIGNING_KEY,
                )
        if not jwks_url:
            return SignatureFailed(kind="failed", reason=TokenFailureReason.UNKNOWN_KID, header=header)
        return self._lookup_remote_key(token, header, jwks_url)

    def _lookup_remote_key(
        self, token: str, header: TokenHeaderInfo, jwks_url: str
    ) -> tuple[KeySource, EllipticCurvePublicKey] | SignatureFailed:
        unreachable = SignatureFailed(kind="failed", reason=TokenFailureReason.JWKS_UNREACHABLE, header=header)
        failed_at = self._failed_at.get(jwks_url)
        if failed_at is not None and self._monotonic() - failed_at < JWKS_FAILURE_BACKOFF_SECONDS:
            return unreachable
        try:
            remote = self._client(jwks_url).get_signing_key_from_jwt(token)
        except PyJWKClientConnectionError:
            self._failed_at[jwks_url] = self._monotonic()
            return unreachable
        except (PyJWKClientError, jwt.PyJWTError, ValueError):
            return SignatureFailed(kind="failed", reason=TokenFailureReason.UNKNOWN_KID, header=header)
        self._failed_at.pop(jwks_url, None)
        if not isinstance(remote.key, EllipticCurvePublicKey):
            return SignatureFailed(
                kind="failed",
                reason=TokenFailureReason.WRONG_ALGORITHM,
                header=header,
                key_source=KeySource.JWKS_URL,
            )
        return (KeySource.JWKS_URL, remote.key)

    def _client(self, jwks_url: str) -> PyJWKClient:
        with self._lock:
            client = self._clients.get(jwks_url)
            if client is None:
                client = PyJWKClient(
                    jwks_url, cache_keys=True, lifespan=JWKS_CACHE_SECONDS, timeout=JWKS_TIMEOUT_SECONDS
                )
                self._clients[jwks_url] = client
            return client


JwksHostTokenVerifier = CompositeHostTokenVerifier
