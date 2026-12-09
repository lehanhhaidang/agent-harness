"""Chat run events, as stored in the run's stream and sent to the widget (docs/CHAT_STREAMING.md).

A tagged union on `type`. Clients must ignore types they do not know.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from enums.chat import ChatErrorCode, ToolCallStatus

EXCERPT_CHARS = 300


class _Event(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: UUID
    conversation_id: UUID
    created_at: datetime


class RunStarted(_Event):
    type: Literal["run_started"] = "run_started"


class RetrievedSource(BaseModel):
    """A knowledge chunk given to the model, as shown to the end user (the chunk itself is stored on the message)."""

    model_config = ConfigDict(frozen=True)

    position: int
    """1-based, the number the chunk has in the prompt."""
    knowledge_base_id: UUID
    document_id: UUID | None
    """None for a record from an external knowledge base; `document_name` is then its title."""
    document_name: str
    segment_id: UUID | None
    page: int | None
    score: float
    excerpt: str
    """The start of the chunk, at most `EXCERPT_CHARS` characters."""


class Retrieval(_Event):
    """Sent before the answer when the app has knowledge bases. `sources` is empty when nothing the
    caller may read matched, or when the app hides sources."""

    type: Literal["retrieval"] = "retrieval"
    sources: list[RetrievedSource]


class TextDelta(_Event):
    type: Literal["text_delta"] = "text_delta"
    text: str


class Usage(BaseModel):
    model_config = ConfigDict(frozen=True)

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


class MessageEnd(_Event):
    type: Literal["message_end"] = "message_end"
    usage: Usage
    latency_ms: int


class RunError(_Event):
    type: Literal["error"] = "error"
    code: ChatErrorCode
    status: int
    message: str


class Stopped(_Event):
    type: Literal["stopped"] = "stopped"


class ToolCallStarted(_Event):
    """The model called a tool. Arguments are not sent: they are stored on the message for admins."""

    type: Literal["tool_call_started"] = "tool_call_started"
    call_id: str
    tool: str


class ToolCallFinished(_Event):
    """A tool call ended. Its result is not sent: it is stored on the message for admins."""

    type: Literal["tool_call_finished"] = "tool_call_finished"
    call_id: str
    tool: str
    status: ToolCallStatus
    error_code: str | None = None


RunEvent = Annotated[
    RunStarted | Retrieval | TextDelta | ToolCallStarted | ToolCallFinished | MessageEnd | RunError | Stopped,
    Field(discriminator="type"),
]
RUN_EVENT = TypeAdapter(RunEvent)
TERMINAL_EVENT_TYPES = frozenset({"message_end", "error", "stopped"})


def is_terminal(event: RunEvent) -> bool:
    return event.type in TERMINAL_EVENT_TYPES
