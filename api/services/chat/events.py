"""Chat run events, as stored in the run's stream and sent to the widget (docs/CHAT_STREAMING.md).

A tagged union on `type`. Clients must ignore types they do not know.
"""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from enums.approvals import InputKind
from enums.chat import ChatErrorCode, ToolCallStatus
from enums.tool_policy import ToolApprover

EXCERPT_CHARS = 300


class _Event(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: UUID
    conversation_id: UUID
    created_at: datetime


class RunStarted(_Event):
    type: Literal["run_started"] = "run_started"


class RetrievedSource(BaseModel):
    """A knowledge chunk the answer cites, as shown to the end user (the chunk itself is stored on the message)."""

    model_config = ConfigDict(frozen=True)

    position: int
    """1-based, the number that cites it in the answer: `[1]`."""
    knowledge_base_id: UUID
    document_id: UUID | None
    """None for a record from an external knowledge base; `document_name` is then its title."""
    document_name: str
    segment_id: UUID | None
    page: int | None
    score: float
    excerpt: str
    """The start of the chunk, at most `EXCERPT_CHARS` characters."""
    heading: str = ""
    """Path of the chunk's section, such as "Chapter 1 > Leave"; empty when it has none."""


class Retrieval(_Event):
    """Sent before the text that cites a source for the first time. `sources` are all sources cited so far, so a client
    replaces the list it shows. Never sent when the answer cites nothing or the app hides sources."""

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
    label: str | None = None
    """What the admin calls this tool; show it instead of `tool`, which may be an internal name."""


class ToolCallFinished(_Event):
    """A tool call ended. Its result is not sent: it is stored on the message for admins."""

    type: Literal["tool_call_finished"] = "tool_call_finished"
    call_id: str
    tool: str
    label: str | None = None
    status: ToolCallStatus
    error_code: str | None = None


class InputOptionView(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    label: str


class InputRequest(BaseModel):
    """One tool call that waits for a person: an approval, or a question (specs P3-07 and P4-01)."""

    model_config = ConfigDict(frozen=True)

    request_id: UUID
    tool: str
    approver: ToolApprover
    expires_at: datetime
    arguments: dict[str, Any] | None = None
    """Only when the end user decides an approval: they must see what they confirm. Null otherwise."""
    label: str | None = None
    descriptions: dict[str, str] = Field(default_factory=dict)
    """What the arguments mean, by dotted path; sent together with `arguments`."""
    kind: InputKind = InputKind.APPROVAL
    message: str | None = None
    """What a question says; null for an approval."""
    options: list[InputOptionView] = Field(default_factory=list)
    """A `choose` question's options."""
    multiple: bool = False
    """Whether a `choose` question allows several options."""
    form: dict[str, Any] | None = None
    """A `form` question's JSON Schema. A field with `format: "secret"` is entered in a separate dialog."""


class InputRequired(_Event):
    """The run waits. The stream ends here for now, but the run does not: after the decisions its events continue."""

    type: Literal["input_required"] = "input_required"
    requests: list[InputRequest]


RunEvent = Annotated[
    RunStarted
    | Retrieval
    | TextDelta
    | ToolCallStarted
    | ToolCallFinished
    | InputRequired
    | MessageEnd
    | RunError
    | Stopped,
    Field(discriminator="type"),
]
RUN_EVENT = TypeAdapter(RunEvent)
TERMINAL_EVENT_TYPES = frozenset({"message_end", "error", "stopped"})


def is_terminal(event: RunEvent) -> bool:
    return event.type in TERMINAL_EVENT_TYPES


def ends_stream(event: RunEvent) -> bool:
    """Whether a reader should stop here: the run ended, or it waits for a person."""
    return is_terminal(event) or event.type == "input_required"
