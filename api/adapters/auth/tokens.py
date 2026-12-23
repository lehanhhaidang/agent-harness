"""Signed tokens for admin sessions: the access token (JWT) and the CSRF token."""

import hashlib
import hmac
import secrets
from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID

import jwt

from libs.caller import AccountId, WorkspaceId
from services.accounts.contracts import AccessClaims, InvalidSessionError

ALGORITHM = "HS256"
ISSUER = "agent-harness"
TOKEN_TYPE = "admin_access"


class JwtAccessTokenCodec:
    """HS256 JWT signed with a key derived from the master key. The algorithm is pinned on decode."""

    def __init__(self, key: bytes, ttl_seconds: int, clock: Callable[[], datetime]) -> None:
        self._key = key
        self._ttl = timedelta(seconds=ttl_seconds)
        self._clock = clock

    def issue(self, claims: AccessClaims) -> str:
        now = self._clock()
        payload = {
            "iss": ISSUER,
            "typ": TOKEN_TYPE,
            "sub": str(claims.account_id),
            "wid": str(claims.workspace_id),
            "ver": claims.session_version,
            "iat": now,
            "exp": now + self._ttl,
        }
        return jwt.encode(payload, self._key, algorithm=ALGORITHM)

    def decode(self, token: str) -> AccessClaims:
        try:
            payload = jwt.decode(
                token,
                self._key,
                algorithms=[ALGORITHM],
                issuer=ISSUER,
                options={"require": ["exp", "iat", "iss", "sub", "wid", "typ"]},
            )
            if payload["typ"] != TOKEN_TYPE:
                raise InvalidSessionError
            return AccessClaims(
                account_id=AccountId(UUID(payload["sub"])),
                workspace_id=WorkspaceId(UUID(payload["wid"])),
                session_version=int(payload.get("ver", 0)),
            )
        except (jwt.PyJWTError, ValueError, KeyError) as error:
            raise InvalidSessionError from error


class CsrfTokens:
    """Double-submit CSRF tokens bound to an account: `nonce.signature`, where the signature covers both."""

    def __init__(self, key: bytes) -> None:
        self._key = key

    def issue(self, account_id: AccountId) -> str:
        nonce = secrets.token_urlsafe(16)
        return f"{nonce}.{self._sign(nonce, account_id)}"

    def verify(self, token: str, account_id: AccountId) -> bool:
        nonce, _, signature = token.partition(".")
        return bool(nonce and signature) and hmac.compare_digest(signature, self._sign(nonce, account_id))

    def _sign(self, nonce: str, account_id: AccountId) -> str:
        return hmac.new(self._key, f"{nonce}:{account_id}".encode(), hashlib.sha256).hexdigest()
