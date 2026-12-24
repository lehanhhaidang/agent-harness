"""Guard each request individually, including every next page. Reject automatic redirects."""

from dataclasses import dataclass
from typing import Any

import httpx

from adapters.workflows.client_tokens import ClientTokens
from adapters.workflows.http_auth import check_target, with_auth, without_secret
from enums.http_credentials import HttpCredentialKind
from libs.outbound_http import OutboundHttp, OutboundNetworkCheck, OutboundRefusedError
from services.http_credentials.contracts import HttpAuth
from services.workflows.resources import WebResponse
from services.workflows.run_contracts import HttpFailedError, NodeFailedError

NOT_REACHED = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
"""Failures before any byte of the request left."""
PASSING_STATUS = frozenset({408, 429})
"""Refusals that may be gone on the next try, besides every 5xx."""


def _refused(response: httpx.Response) -> HttpFailedError:
    status = response.status_code
    after = response.headers.get("retry-after", "")
    return HttpFailedError(
        f"HTTP {status}",
        status=status,
        may_have_acted=status != 429,
        retryable=status in PASSING_STATUS or status >= 500,
        retry_after_seconds=int(after) if after.isascii() and after.isdigit() else None,
    )


@dataclass(frozen=True)
class GuardedResourceHttp:
    outbound: OutboundHttp
    network: OutboundNetworkCheck
    max_bytes: int
    tokens: ClientTokens | None = None

    def request(
        self, method: str, url: str, headers: dict[str, str], body: dict[str, Any] | None, auth: HttpAuth | None
    ) -> WebResponse:
        if auth is None or auth.kind is not HttpCredentialKind.OAUTH2_CLIENT:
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

    def _send(
        self, method: str, url: str, headers: dict[str, str], body: dict[str, Any] | None, auth: HttpAuth | None
    ) -> WebResponse:
        try:
            target = self._target(url, auth)
            if auth is not None:
                target, headers = with_auth(auth, target, headers)
            with (
                self.outbound.client() as client,
                client.stream(method, target, headers=headers, json=body, follow_redirects=False) as response,
            ):
                if not response.is_success:
                    raise _refused(response)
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
