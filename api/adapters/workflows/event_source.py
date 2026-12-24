"""Connections to streams of server-sent events, through the same guard as an HTTP step (spec W11-07)."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx

from adapters.workflows.http_auth import without_secret
from adapters.workflows.resource_http import GuardedResourceHttp
from libs.outbound_http import OutboundRefusedError
from libs.sse import EventReader, EventTooLargeError, ServerEvent
from providers.tool.web import USER_AGENT
from services.http_credentials.contracts import HttpAuth
from services.workflows.listeners import StreamFailedError
from services.workflows.run_contracts import HttpFailedError, NodeFailedError

ANSWER_SECONDS = 10.0
SILENCE_SECONDS = 3600.0
"""A connection that died unnoticed looks like a quiet one, so a quiet one is made anew."""
PASSING_STATUS = frozenset({408, 429, 500, 502, 503, 504})
MIME = "text/event-stream"


class HttpEventConnection:
    def __init__(self, response: httpx.Response, reader: EventReader, auth: HttpAuth | None) -> None:
        self._response, self._reader, self._auth = response, reader, auth

    @property
    def last_id(self) -> str:
        return self._reader.last_id

    @property
    def retry_seconds(self) -> float | None:
        return self._reader.retry_seconds

    async def events(self) -> AsyncIterator[ServerEvent]:
        try:
            async for chunk in self._response.aiter_bytes():
                for event in self._reader.feed(chunk):
                    yield self._shown(event)
        except EventTooLargeError as error:
            raise StreamFailedError("event_too_large") from error
        except (httpx.HTTPError, OSError) as error:
            raise StreamFailedError("connection_failed") from error

    def _shown(self, event: ServerEvent) -> ServerEvent:
        if self._auth is None:
            return event
        return ServerEvent(without_secret(self._auth, event.data.encode()).decode("utf-8", "replace"), event.name)


@dataclass(frozen=True, slots=True)
class HttpEventSource:
    http: GuardedResourceHttp
    max_event_bytes: int

    @asynccontextmanager
    async def connect(self, url: str, auth: HttpAuth | None, last_id: str) -> AsyncGenerator[HttpEventConnection]:
        async with self.http.outbound.async_client() as client:
            response, used = await self._open(client, url, auth, last_id)
            try:
                yield HttpEventConnection(response, EventReader(self.max_event_bytes, last_id), used)
            finally:
                await response.aclose()

    async def _open(
        self, client: httpx.AsyncClient, url: str, auth: HttpAuth | None, last_id: str
    ) -> tuple[httpx.Response, HttpAuth | None]:
        response, used = await self._ask(client, url, auth, last_id)
        if response.status_code == 401 and self.http.renews(auth):
            await response.aclose()
            response, used = await self._ask(client, url, auth, last_id, renew=True)
        status, mime = response.status_code, response.headers.get("content-type", "").partition(";")[0].strip().lower()
        if status == 200 and mime == MIME:
            return response, used
        await response.aclose()
        if status == 200:
            raise StreamFailedError("not_an_event_stream", mime or None, lasting=True)
        raise StreamFailedError("stream_refused", f"HTTP {status}", lasting=status not in PASSING_STATUS)

    async def _ask(
        self, client: httpx.AsyncClient, url: str, auth: HttpAuth | None, last_id: str, *, renew: bool = False
    ) -> tuple[httpx.Response, HttpAuth | None]:
        headers = {"Accept": MIME, "Cache-Control": "no-store", "User-Agent": USER_AGENT}
        if last_id.isascii() and last_id.isprintable() and last_id:
            headers["Last-Event-ID"] = last_id
        try:
            target, headers, used = await asyncio.to_thread(self.http.signed, url, headers, auth, renew=renew)
            timeout = httpx.Timeout(ANSWER_SECONDS, read=SILENCE_SECONDS)
            request = client.build_request("GET", target, headers=headers, timeout=timeout)
            async with asyncio.timeout(ANSWER_SECONDS):
                # A credential in a header of its own would go along to wherever a redirect leads.
                return await client.send(request, stream=True, follow_redirects=auth is None), used
        except (httpx.HTTPError, OSError) as error:  # `TimeoutError` is an `OSError`
            raise StreamFailedError("connection_failed") from error
        except HttpFailedError as error:
            raise StreamFailedError(error.code, error.message, lasting=not error.retryable) from error
        except NodeFailedError as error:
            raise StreamFailedError(error.code, error.message, lasting=True) from error
        except (OutboundRefusedError, httpx.InvalidURL, ValueError) as error:
            raise StreamFailedError("address_not_allowed", lasting=True) from error
