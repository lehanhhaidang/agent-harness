"""Guard each request individually, including every next page. Reject automatic redirects."""

import json
from dataclasses import dataclass
from typing import Any

import httpx

from adapters.workflows.client_tokens import ClientTokens
from adapters.workflows.http_auth import check_target, with_auth, without_secret
from enums.http_credentials import HttpCredentialKind
from libs.outbound_http import OutboundHttp, OutboundNetworkCheck, OutboundRefusedError
from services.http_credentials.contracts import HttpAuth
from services.workflows.resources import Body, WebResponse
from services.workflows.run_contracts import HttpFailedError, NodeFailedError

NOT_REACHED = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
"""Failures before any byte of the request left."""
MAX_REFUSAL_BYTES = 64 * 1024
MAX_SAID = 300
TOKEN_KINDS = frozenset({HttpCredentialKind.OAUTH2_CLIENT, HttpCredentialKind.OAUTH2_USER})
PASSING_STATUS = frozenset({408, 429})
"""Refusals that may be gone on the next try, besides every 5xx."""


def _refused(response: httpx.Response, auth: HttpAuth | None) -> HttpFailedError:
    status = response.status_code
    said = _said(response, auth)
    after = response.headers.get("retry-after", "")
    return HttpFailedError(
        f"HTTP {status}: {said}" if said else f"HTTP {status}",
        status=status,
        may_have_acted=status != 429,
        retryable=status in PASSING_STATUS or status >= 500,
        retry_after_seconds=int(after) if after.isascii() and after.isdigit() else None,
    )


def _said(response: httpx.Response, auth: HttpAuth | None) -> str:
    """The service's own words about the refusal, for the people who read the run."""
    data = bytearray()
    try:
        for chunk in response.iter_bytes():
            data.extend(chunk)
            if len(data) > MAX_REFUSAL_BYTES:
                return ""
        found = _message(json.loads(without_secret(auth, bytes(data)) if auth is not None else bytes(data)))
    except (httpx.HTTPError, OSError, ValueError):
        return ""
    return " ".join(found.split())[:MAX_SAID] if found else ""


def _message(value: Any, depth: int = 0) -> str | None:
    """The first message in an error answer; services nest it in their own ways."""
    if isinstance(value, list):
        value = value[0] if value else None
    if not isinstance(value, dict) or depth > 3:
        return None
    for name in ("message", "error_message", "error_description", "detail", "title", "error"):
        if isinstance(value.get(name), str) and value[name].strip():
            return value[name]
    inside = (_message(value.get(name), depth + 1) for name in ("error", "errors", "status"))
    return next((text for text in inside if text), None)


@dataclass(frozen=True)
class GuardedResourceHttp:
    outbound: OutboundHttp
    network: OutboundNetworkCheck
    max_bytes: int
    tokens: ClientTokens | None = None

    def request(self, method: str, url: str, headers: dict[str, str], body: Body, auth: HttpAuth | None) -> WebResponse:
        if auth is None or auth.kind not in TOKEN_KINDS:
            return self._send(method, url, headers, body, auth)
        if self.tokens is None:
            raise NodeFailedError("resources_unavailable")
        # Before the token is asked for: an address the credential may not go to gets nothing at all.
        self._target(url, auth)
        try:
            return self._send(method, url, headers, body, _bearer(auth, self.tokens.token(auth)))
        except HttpFailedError as error:
            if error.status != 401:
                raise
        # Refused, so nothing was done: the token may have ended early.
        return self._send(method, url, headers, body, _bearer(auth, self.tokens.token(auth, renew=True)))

    def renews(self, auth: HttpAuth | None) -> bool:
        """Whether the credential can get a new token when a service refuses the one it has."""
        return auth is not None and auth.kind in TOKEN_KINDS

    def signed(
        self, url: str, headers: dict[str, str], auth: HttpAuth | None, *, renew: bool = False
    ) -> tuple[httpx.URL, dict[str, str], HttpAuth | None]:
        """The address, headers and credential to send, for a request made elsewhere. Raises `NodeFailedError`."""
        target = self._target(url, auth)
        if auth is None:
            return target, headers, None
        if self.renews(auth):
            if self.tokens is None:
                raise NodeFailedError("resources_unavailable")
            auth = _bearer(auth, self.tokens.token(auth, renew=renew))
        target, headers = with_auth(auth, target, headers)
        return target, headers, auth

    def _target(self, url: str, auth: HttpAuth | None) -> httpx.URL:
        try:
            target = httpx.URL(url)
        except httpx.InvalidURL as error:
            raise NodeFailedError("request_failed", "This address is not allowed.", retryable=False) from error
        if target.userinfo or target.scheme not in ("https", "http") or not target.host:
            raise NodeFailedError("invalid_url", retryable=False)
        if auth is not None:
            check_target(auth, target, self.network)
        return target

    def _send(self, method: str, url: str, headers: dict[str, str], body: Body, auth: HttpAuth | None) -> WebResponse:
        try:
            target = self._target(url, auth)
            if auth is not None:
                target, headers = with_auth(auth, target, headers)
            with (
                self.outbound.client() as client,
                client.stream(method, target, headers=headers, json=body, follow_redirects=False) as response,
            ):
                if not response.is_success:
                    raise _refused(response, auth)
                data = bytearray()
                for chunk in response.iter_bytes():
                    if len(data) + len(chunk) > self.max_bytes:
                        raise NodeFailedError("response_too_large", retryable=False)
                    data.extend(chunk)
                safe = {
                    k: v
                    for k, v in response.headers.items()
                    if k in ("content-type", "content-length", "date", "last-modified")
                }
                answer = bytes(data)
                return WebResponse(
                    response.status_code, safe, without_secret(auth, answer) if auth is not None else answer
                )
        except NOT_REACHED as error:
            raise HttpFailedError("The service could not be reached.", may_have_acted=False, retryable=True) from error
        except (httpx.HTTPError, OSError) as error:
            raise HttpFailedError(
                "The connection broke before the answer came.", may_have_acted=True, retryable=True
            ) from error
        except (OutboundRefusedError, httpx.InvalidURL, ValueError) as error:
            raise NodeFailedError("request_failed", "This address is not allowed.", retryable=False) from error


def _bearer(auth: HttpAuth, token: str) -> HttpAuth:
    return HttpAuth(HttpCredentialKind.BEARER, auth.allowed_hosts, {"token": token})
