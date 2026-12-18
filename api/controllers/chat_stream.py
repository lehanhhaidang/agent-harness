"""Relaying a run's events over Server-Sent Events, shared by the widget and `/v1` (docs/CHAT_STREAMING.md).

The run executes in a worker; its events arrive through the run's Redis stream. Waits are `async` and read
Redis through `redis.asyncio`, so a waiting stream holds no thread (FastAPI runs plain `def` handlers in an
external threadpool: https://fastapi.tiangolo.com/async/). Handlers that also touch the database call those
sync use cases through `run_in_threadpool`.
"""

import time
from collections.abc import AsyncIterator
from typing import Any

from fastapi.responses import StreamingResponse
from pydantic import RootModel

from extensions.application_services import ApplicationServices, ChatTransportSettings
from services.chat.contracts import STREAM_START_POSITION, RunId, StoredEvent
from services.chat.events import RUN_EVENT, RunEvent, ends_stream

READ_BLOCK_MS = 1000
START_POSITION = STREAM_START_POSITION
LAST_EVENT_ID_HEADER = "Last-Event-ID"
LAST_EVENT_ID_MAX_LENGTH = 64


class EventStreamResponse(StreamingResponse):
    """A `text/event-stream` response; the media type also tells OpenAPI how these routes respond."""

    media_type = "text/event-stream"


class StreamedEvent(RootModel[RunEvent]):
    """The `data` of each stored event in the stream. `ping` frames carry `{}` and are not part of it."""


# Documents the `data` of each frame, so the generated client types the events.
SSE_RESPONSE: dict[int | str, dict[str, Any]] = {
    200: {"model": StreamedEvent, "description": "The run's events (docs/CHAT_STREAMING.md)."}
}
# `no-transform` stops compression proxies (including Next.js's built-in gzip middleware) from buffering SSE chunks.
SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "X-Accel-Buffering": "no",
    "Connection": "keep-alive",
}
PING = "event: ping\ndata: {}\n\n"


def frame(event: StoredEvent) -> str:
    payload = RUN_EVENT.dump_json(event.event).decode()
    return f"id: {event.event_id}\nevent: {event.event.type}\ndata: {payload}\n\n"


async def relay(services: ApplicationServices, run_id: RunId, after: str) -> AsyncIterator[str]:
    """Ping at once, relay events after `after`, ping when quiet; stop when the run ends or waits, or when idle."""
    settings: ChatTransportSettings = services.chat_transport
    yield PING
    last_event = last_ping = time.monotonic()
    position = after
    while time.monotonic() - last_event < settings.idle_timeout_seconds:
        events = await services.chat.wait_for_events(run_id, position, READ_BLOCK_MS)
        now = time.monotonic()
        for stored in events:
            position = stored.event_id
            yield frame(stored)
            if ends_stream(stored.event):
                return
        if events:
            last_event = last_ping = now
        elif now - last_ping >= settings.ping_seconds:
            last_ping = now
            yield PING


def stream(services: ApplicationServices, run_id: RunId, after: str) -> EventStreamResponse:
    return EventStreamResponse(relay(services, run_id, after), headers=SSE_HEADERS)


async def wait_for_end(
    services: ApplicationServices, run_id: RunId, after: str, timeout_seconds: float
) -> RunEvent | None:
    """The event that ended the run or made it wait, or None when it does not arrive within `timeout_seconds`."""
    deadline = time.monotonic() + timeout_seconds
    position = after
    while (remaining := deadline - time.monotonic()) > 0:
        block_ms = max(1, min(READ_BLOCK_MS, int(remaining * 1000)))
        for stored in await services.chat.wait_for_events(run_id, position, block_ms):
            position = stored.event_id
            if ends_stream(stored.event):
                return stored.event
    return None
