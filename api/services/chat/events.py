"""Chat run events, as stored in the run's stream and sent to the widget (docs/CHAT_STREAMING.md).

A tagged union on `type`. Clients must ignore types they do not know.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from enums.chat import ChatErrorCode


class _Event(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: UUID
    conversation_id: UUID
    created_at: datetime


class RunStarted(_Event):
    type: Literal["run_started"] = "run_started"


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


RunEvent = Annotated[RunStarted | TextDelta | MessageEnd | RunError | Stopped, Field(discriminator="type")]
RUN_EVENT = TypeAdapter(RunEvent)
TERMINAL_EVENT_TYPES = frozenset({"message_end", "error", "stopped"})


def is_terminal(event: RunEvent) -> bool:
    return event.type in TERMINAL_EVENT_TYPES
