"""Chat over Server-Sent Events (contract: docs/CHAT_STREAMING.md).

The handler only relays: the run executes in a worker and its events arrive
through the run's Redis stream. The generator is synchronous, so FastAPI runs it
in its threadpool and the Redis read blocks only that thread.
"""

import time
from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Header, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, RootModel

from controllers.widget.session import WidgetCallerDep
from enums.chat import MessageStatus
from extensions.application_services import ApplicationServices, ChatTransportSettings
from extensions.dependencies import ServicesDep
from services.chat.contracts import ConversationHistory, ConversationId, ConversationSummary, RunId, StoredEvent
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


class ConversationSummaryResponse(BaseModel):
    id: UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class StoredMessageResponse(BaseModel):
    run_id: UUID
    query: str
    answer: str
    status: MessageStatus
    error_code: str | None
    sources: list[RetrievedSource] = Field(default_factory=list)
    created_at: datetime


class ConversationMessagesResponse(BaseModel):
    conversation: ConversationSummaryResponse
    messages: list[StoredMessageResponse]


def _conversation_summary(record: ConversationSummary) -> ConversationSummaryResponse:
    return ConversationSummaryResponse(
        id=record.id,
        title=record.title,
        created_at=record.created_at,
        updated_at=record.updated_at,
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


@router.get("/conversations", response_model=list[ConversationSummaryResponse])
def list_widget_conversations(
    caller: WidgetCallerDep,
    services: ServicesDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[ConversationSummaryResponse]:
    """List the caller's past conversations on this deployment, newest activity first."""
    return [_conversation_summary(row) for row in services.chat.list_conversations(caller, limit)]


@router.get("/conversations/{conversation_id}/messages", response_model=ConversationMessagesResponse)
def get_widget_conversation_messages(
    conversation_id: UUID,
    caller: WidgetCallerDep,
    services: ServicesDep,
) -> ConversationMessagesResponse:
    """Load the chronological message history of one conversation owned by the caller on this deployment."""
    history: ConversationHistory = services.chat.conversation_history(caller, ConversationId(conversation_id))
    return ConversationMessagesResponse(
        conversation=_conversation_summary(history.conversation),
        messages=[
            StoredMessageResponse(
                run_id=msg.run_id,
                query=msg.query,
                answer=msg.answer,
                status=msg.status,
                error_code=msg.error_code,
                sources=[shown_source(source) for source in msg.sources],
                created_at=msg.created_at,
            )
            for msg in history.messages
        ],
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_widget_conversation(
    conversation_id: UUID,
    caller: WidgetCallerDep,
    services: ServicesDep,
) -> None:
    """Delete one conversation and its messages owned by the caller on this deployment."""
    services.chat.delete_conversation(caller, ConversationId(conversation_id))
