"""Chat over Server-Sent Events (contract: docs/CHAT_STREAMING.md).

The handler only relays: the run executes in a worker and its events arrive
through the run's Redis stream. The generator is synchronous, so FastAPI runs it
in its threadpool and the Redis read blocks only that thread.
"""

import time
from collections.abc import Iterator
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Header, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, RootModel

from controllers.widget.session import WidgetCallerDep
from enums.chat import MessageStatus
from extensions.application_services import ApplicationServices, ChatTransportSettings
from extensions.dependencies import ServicesDep
from services.chat.contracts import ConversationId, RunId, StoredEvent
from services.chat.events import RUN_EVENT, RetrievedSource, RunEvent, is_terminal
from services.chat.service import shown_source

router = APIRouter(prefix="/widget/api", tags=["chat"])

READ_BLOCK_MS = 1000


class EventStreamResponse(StreamingResponse):
    """A `text/event-stream` response; the media type also tells OpenAPI how these routes respond."""

    media_type = "text/event-stream"


class StreamedEvent(RootModel[RunEvent]):
    """The `data` of each stored event in the stream. `ping` frames carry `{}` and are not part of it."""


# Documents the `data` of each frame, so the generated client types the events.
SSE_RESPONSE: dict[int | str, dict[str, Any]] = {
    200: {"model": StreamedEvent, "description": "The run's events (docs/CHAT_STREAMING.md)."}
}
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"}


class ChatRequest(BaseModel):
    conversation_id: UUID | None = Field(default=None, description="Omit to start a new conversation.")
    query: str = Field(min_length=1, max_length=8000)


class RunStateResponse(BaseModel):
    run_id: UUID
    conversation_id: UUID
    status: MessageStatus
    answer: str
    error_code: str | None = Field(description="Set when the run failed; same codes as `error` events.")
    sources: list[RetrievedSource] = Field(
        default_factory=list, description="As in the `retrieval` event; empty when the app hides sources."
    )


def _frame(event: StoredEvent) -> str:
    payload = RUN_EVENT.dump_json(event.event).decode()
    return f"id: {event.event_id}\nevent: {event.event.type}\ndata: {payload}\n\n"


PING = "event: ping\ndata: {}\n\n"


def _relay(services: ApplicationServices, run_id: RunId, after: str) -> Iterator[str]:
    """Ping at once, relay events after `after`, ping when quiet, stop at a terminal event or idle timeout."""
    settings: ChatTransportSettings = services.chat_transport
    yield PING
    last_event = last_ping = time.monotonic()
    position = after
    while time.monotonic() - last_event < settings.idle_timeout_seconds:
        events = services.chat.read(run_id, position, READ_BLOCK_MS)
        now = time.monotonic()
        for stored in events:
            position = stored.event_id
            yield _frame(stored)
            if is_terminal(stored.event):
                return
        if events:
            last_event = last_ping = now
        elif now - last_ping >= settings.ping_seconds:
            last_ping = now
            yield PING


def _stream(services: ApplicationServices, run_id: RunId, after: str) -> EventStreamResponse:
    return EventStreamResponse(_relay(services, run_id, after), headers=SSE_HEADERS)


@router.post("/chat", response_class=EventStreamResponse, responses=SSE_RESPONSE)
def chat(body: ChatRequest, caller: WidgetCallerDep, services: ServicesDep) -> EventStreamResponse:
    """Ask a question; the response is the run's event stream."""
    conversation = ConversationId(body.conversation_id) if body.conversation_id else None
    started = services.chat.start(caller, conversation, body.query)
    return _stream(services, started.run_id, started.read_from)


@router.get("/runs/{run_id}/events", response_class=EventStreamResponse, responses=SSE_RESPONSE)
def resume_events(
    run_id: UUID,
    caller: WidgetCallerDep,
    services: ServicesDep,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID", max_length=64)] = None,
) -> EventStreamResponse:
    """Reconnect to a run's events after `Last-Event-ID` (or from the start)."""
    run = services.chat.run(caller, RunId(run_id))
    return _stream(services, run.run_id, last_event_id or "0-0")


@router.get("/runs/{run_id}", response_model=RunStateResponse)
def get_run(run_id: UUID, caller: WidgetCallerDep, services: ServicesDep) -> RunStateResponse:
    """The run's stored state: the final answer once it has finished, also after its stream expired."""
    run = services.chat.run(caller, RunId(run_id))
    return RunStateResponse(
        run_id=run.run_id,
        conversation_id=run.conversation_id,
        status=run.status,
        answer=run.answer,
        error_code=run.error_code,
        sources=[shown_source(source) for source in run.sources],
    )


@router.post("/runs/{run_id}/stop", status_code=status.HTTP_202_ACCEPTED)
def stop_run(run_id: UUID, caller: WidgetCallerDep, services: ServicesDep) -> None:
    """Ask the worker to stop; the stream then ends with a `stopped` event."""
    services.chat.stop(caller, RunId(run_id))
