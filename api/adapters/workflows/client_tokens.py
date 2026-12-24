"""Access tokens for the OAuth2 client credentials grant (RFC 6749, section 4.4; spec W10-06)."""

import base64
import json
import re
from typing import Any, Protocol
from urllib.parse import quote_plus

import httpx
from redis import Redis

from adapters.redis_keys import HTTP_TOKEN_PREFIX, redis_key
from libs.outbound_http import OutboundHttp, OutboundNetworkCheck, OutboundRefusedError
from services.http_credentials.contracts import HttpAuth
from services.providers.contracts import CredentialCipher
from services.workflows.run_contracts import HttpFailedError

MARGIN_SECONDS = 60
"""A token is replaced this long before it ends, so it does not end on its way."""
UNKNOWN_LIFE_SECONDS = 300
"""How long a token is kept when the server does not say how long it lasts."""
TIMEOUT_SECONDS = 20.0
MAX_ANSWER_BYTES = 64 * 1024
ERROR_CODE = re.compile(r"[a-z_]{1,60}")
"""The codes of RFC 6749. Any other text of the server is not shown: it may repeat the secret."""


class TokenStore(Protocol):
    def get(self, key: str) -> str | None: ...

    def put(self, key: str, token: str, seconds: int) -> None: ...


class RedisTokenStore:
    """Tokens encrypted at rest; each disappears when its time is over."""

    def __init__(self, redis: Redis, cipher: CredentialCipher) -> None:
        self._redis = redis
        self._cipher = cipher

    def get(self, key: str) -> str | None:
        raw = self._redis.get(redis_key(HTTP_TOKEN_PREFIX, key))
        if not isinstance(raw, str | bytes):
            return None
        return self._cipher.decrypt(raw if isinstance(raw, str) else raw.decode(), _context(key))

    def put(self, key: str, token: str, seconds: int) -> None:
        self._redis.set(redis_key(HTTP_TOKEN_PREFIX, key), self._cipher.encrypt(token, _context(key)), ex=seconds)


class ClientTokens:
    def __init__(self, outbound: OutboundHttp, network: OutboundNetworkCheck, store: TokenStore) -> None:
        self._outbound = outbound
        self._network = network
        self._store = store

    def token(self, auth: HttpAuth, *, renew: bool = False) -> str:
        """A kept token, or a new one. Raises `HttpFailedError` (`credential_token_failed`)."""
        kept = None if renew else self._store.get(auth.key)
        if kept:
            return kept
        token, seconds = self._ask(auth)
        if seconds > 0:
            self._store.put(auth.key, token, seconds)
        return token

    def _ask(self, auth: HttpAuth) -> tuple[str, int]:
        values = auth.values
        headers = {"Accept": "application/json"}
        form = {"grant_type": "client_credentials"}
        if values.get("scope"):
            form["scope"] = values["scope"]
        if values.get("client_auth") == "body":
            form |= {"client_id": values["client_id"], "client_secret": values["client_secret"]}
        else:
            pair = f"{quote_plus(values['client_id'])}:{quote_plus(values['client_secret'])}"
            headers["Authorization"] = f"Basic {base64.b64encode(pair.encode()).decode()}"
        status, answer = self._post(values["token_url"], headers, form)
        if status != 200:
            code = answer.get("error")
            says = code if isinstance(code, str) and ERROR_CODE.fullmatch(code) else f"HTTP {status}"
            raise _failed(f"The token server refused: {says}.", retryable=status in {408, 429} or status >= 500)
        token = answer.get("access_token")
        if not isinstance(token, str) or not token or not (token.isascii() and token.isprintable()):
            raise _failed("The token server sent no token.")
        return token, _seconds(answer.get("expires_in"))

    def _post(self, url: str, headers: dict[str, str], form: dict[str, str]) -> tuple[int, dict[str, Any]]:
        try:
            if httpx.URL(url).scheme != "https" and not self._network.in_allowed_network(url):
                raise _failed("The token address must use https. Nothing was sent.")
            with (
                self._outbound.client() as client,
                client.stream(
                    "POST", url, headers=headers, data=form, follow_redirects=False, timeout=TIMEOUT_SECONDS
                ) as response,
            ):
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data) > MAX_ANSWER_BYTES:
                        raise _failed("The token server sent too much.")
                return response.status_code, _object(bytes(data))
        except (httpx.HTTPError, OSError) as error:
            raise _failed("The token server could not be reached.", retryable=True) from error
        except (OutboundRefusedError, httpx.InvalidURL) as error:
            raise _failed("The token address is not allowed.") from error


def _context(key: str) -> str:
    return f"http-token:{key}"


def _failed(message: str, *, retryable: bool = False) -> HttpFailedError:
    """The API itself was not called, so nothing was done there."""
    return HttpFailedError(message, may_have_acted=False, code="credential_token_failed", retryable=retryable)


def _object(data: bytes) -> dict[str, Any]:
    try:
        value = json.loads(data)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _seconds(ends_in: Any) -> int:
    """How long to keep a token that ends in `ends_in` seconds; some servers send the number as text."""
    try:
        return int(ends_in) - MARGIN_SECONDS
    except (TypeError, ValueError, OverflowError):
        return UNKNOWN_LIFE_SECONDS
