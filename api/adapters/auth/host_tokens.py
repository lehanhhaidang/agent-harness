"""Verify host-signed JWTs (ES256) against static deployment signing keys and optional JWKS URLs.

The algorithm is pinned to ES256 and the token header's `kid` is required. Static signing keys
configured on the deployment are checked in memory first; `jwks_url` is queried only when configured
and `kid` is not among the static keys. The raw `EllipticCurvePublicKey` is passed to `jwt.decode`
with `algorithms=["ES256"]` (avoiding `PyJWK` algorithm-binding pitfalls such as CVE-2026-48523).

A workspace admin types `jwks_url`, so it is fetched like any other such address (spec P6-12): through the guarded
outbound client, over https unless the operator allowed the network, and with a limit on size and on time.
Invariant: slow or failing addresses never hold more than `JWKS_MAX_WAITING` of the API's threads.
"""

import asyncio
import json
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.ec import EllipticCurvePublicKey
from jwt import PyJWKClient, PyJWKSet
from jwt.algorithms import ECAlgorithm
from jwt.exceptions import PyJWKClientConnectionError, PyJWKClientError, PyJWTError

from enums.deployments import KeySource, TokenFailureReason
from libs.outbound_http import OutboundHttp, OutboundNetworkCheck, OutboundRefusedError, blocked_by_policy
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
JWKS_FETCH_SECONDS = 5.0
"""For one whole fetch: connecting, headers, and body. A limit per read would let a server drip forever."""
JWKS_MAX_BYTES = 256 * 1024
JWKS_FAILURE_BACKOFF_SECONDS = 30
"""How long an address that failed is left alone. PyJWKClient limits refetches only while the address answers."""
JWKS_MAX_WAITING = 10
"""Sign-ins that may look up a remote key at once, of the 40 threads that serve the API's blocking endpoints."""
JWKS_TURN_SECONDS = 0.25
"""How long one more waits for its turn. Keys already fetched are found in far less."""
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


class GuardedOutbound(OutboundHttp, OutboundNetworkCheck, Protocol):
    """What fetching a key set needs of the guarded outbound client."""


class _JwksBlockedError(PyJWKClientConnectionError):
    """The address may not be fetched; nothing was sent."""


class _GuardedJwkClient(PyJWKClient):
    """Replaces how PyJWKClient fetches; its cache and key lookup stay.

    PyJWKClient calls `fetch_data` with its lock held, so callers wait for one fetch. When that fails, those who
    waited fail too instead of each fetching again.
    """

    def __init__(self, url: str, outbound: GuardedOutbound, monotonic: Callable[[], float]) -> None:
        super().__init__(url, cache_keys=True, lifespan=JWKS_CACHE_SECONDS)
        self._outbound = outbound
        self._monotonic = monotonic
        self._failure: tuple[float, type[PyJWKClientError]] | None = None

    def fetch_data(self) -> PyJWKSet:
        """Raises `_JwksBlockedError`, `PyJWKClientConnectionError`, or `PyJWKClientError` when it is no key set."""
        if self._failure is not None:
            failed_at, kind = self._failure
            if self._monotonic() - failed_at < JWKS_FAILURE_BACKOFF_SECONDS:
                raise kind("The JWKS URL failed a moment ago.")
        try:
            keys = _key_set(self._download())
        except PyJWKClientError as error:
            self._failure = (self._monotonic(), type(error))
            raise
        self._failure = None
        return keys

    def _download(self) -> bytes:
        deadline = time.monotonic() + JWKS_FETCH_SECONDS
        try:
            if urlsplit(self.uri).scheme != "https" and not self._outbound.in_allowed_network(self.uri):
                raise _JwksBlockedError("The JWKS URL must use https.")
            # Only cancelling stops a server that drips its headers, so the fetch is async. Callers are blocking
            # endpoints on their own threads, where no event loop runs.
            return asyncio.run(self._get(deadline - time.monotonic()))
        except (OutboundRefusedError, httpx.HTTPError, httpx.InvalidURL, OSError) as error:
            if blocked_by_policy(error):
                raise _JwksBlockedError("The JWKS URL is not allowed.") from error
            raise PyJWKClientConnectionError("The JWKS URL could not be fetched.") from error

    async def _get(self, seconds: float) -> bytes:
        async with (
            asyncio.timeout(seconds),
            self._outbound.async_client() as client,
            client.stream("GET", self.uri, headers={"Accept-Encoding": "identity"}, follow_redirects=False) as response,
        ):
            if response.status_code != httpx.codes.OK:
                raise PyJWKClientConnectionError(f"The JWKS URL answered with status {response.status_code}.")
            body = bytearray()
            # Raw: a compressed answer could grow far past the limit while it is unpacked.
            async for chunk in response.aiter_raw():
                body += chunk
                if len(body) > JWKS_MAX_BYTES:
                    raise PyJWKClientConnectionError("The answer of the JWKS URL is too large.")
            return bytes(body)


def _key_set(body: bytes) -> PyJWKSet:
    try:
        data = json.loads(body)
        if not isinstance(data, dict):
            raise PyJWKClientError("The JWKS URL did not return a JSON object.")
        return PyJWKSet.from_dict(data)
    except (PyJWTError, ValueError, RecursionError) as error:
        raise PyJWKClientError("The JWKS URL did not return a key set.") from error


class CompositeHostTokenVerifier:
    def __init__(self, outbound: GuardedOutbound, monotonic: Callable[[], float] = time.monotonic) -> None:
        self.outbound = outbound
        self._clients: dict[str, _GuardedJwkClient] = {}
        self._turns = threading.BoundedSemaphore(JWKS_MAX_WAITING)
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
        if not self._turns.acquire(timeout=JWKS_TURN_SECONDS):
            return unreachable
        try:
            remote = self._client(jwks_url).get_signing_key_from_jwt(token)
        except _JwksBlockedError:
            return SignatureFailed(kind="failed", reason=TokenFailureReason.JWKS_BLOCKED, header=header)
        except PyJWKClientConnectionError:
            return unreachable
        except (PyJWKClientError, jwt.PyJWTError, ValueError):
            return SignatureFailed(kind="failed", reason=TokenFailureReason.UNKNOWN_KID, header=header)
        finally:
            self._turns.release()
        if not isinstance(remote.key, EllipticCurvePublicKey):
            return SignatureFailed(
                kind="failed",
                reason=TokenFailureReason.WRONG_ALGORITHM,
                header=header,
                key_source=KeySource.JWKS_URL,
            )
        return (KeySource.JWKS_URL, remote.key)

    def _client(self, jwks_url: str) -> _GuardedJwkClient:
        with self._lock:
            client = self._clients.get(jwks_url)
            if client is None:
                client = _GuardedJwkClient(jwks_url, self.outbound, self._monotonic)
                self._clients[jwks_url] = client
            return client
