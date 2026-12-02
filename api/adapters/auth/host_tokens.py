"""Verify host-signed JWTs (ES256) against the app's JWKS.

The algorithm is pinned to ES256 and the token header is used only to pick the
key by `kid`; it never chooses the algorithm. Issuer and audience are checked
when the app configures them. JWKS responses are cached per URL.
"""

from collections.abc import Mapping
from typing import Any

import jwt
from jwt import PyJWKClient

from services.widget.contracts import HostClaims, InvalidHostTokenError, PublicApp

ALGORITHMS = ["ES256"]
LEEWAY_SECONDS = 30
JWKS_CACHE_SECONDS = 300
JWKS_TIMEOUT_SECONDS = 5
ATTRIBUTE_CLAIMS = ("name", "email")


def _roles(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return tuple(part for part in value.replace(",", " ").split() if part)
    if isinstance(value, list):
        return tuple(item for item in value if isinstance(item, str))
    return ()


def _attributes(payload: Mapping[str, Any]) -> dict[str, str]:
    return {name: payload[name] for name in ATTRIBUTE_CLAIMS if isinstance(payload.get(name), str)}


class JwksHostTokenVerifier:
    def __init__(self) -> None:
        self._clients: dict[str, PyJWKClient] = {}

    def verify(self, token: str, app: PublicApp) -> HostClaims:
        if not app.jwks_url:
            raise InvalidHostTokenError
        try:
            signing_key = self._client(app.jwks_url).get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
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
        return HostClaims(subject=subject, roles=_roles(payload.get(app.roles_claim)), attributes=_attributes(payload))

    def _client(self, jwks_url: str) -> PyJWKClient:
        client = self._clients.get(jwks_url)
        if client is None:
            client = PyJWKClient(jwks_url, cache_keys=True, lifespan=JWKS_CACHE_SECONDS, timeout=JWKS_TIMEOUT_SECONDS)
            self._clients[jwks_url] = client
        return client
