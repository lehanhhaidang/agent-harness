"""Records, ports, and errors of the chat slice."""

from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, NewType, Protocol
from uuid import UUID

from enums.approvals import ApprovalDecision, InputAction, InputAsker, InputKind
from enums.chat import ChatErrorCode, MessageStatus, ToolCallStatus
from enums.providers import ProviderErrorKind
from enums.tool_policy import ToolApprover
from enums.tools import AdminToolGroup
from libs.caller import AppId, DeploymentId, EndUserId, WorkspaceId
from services.chat.events import InputRequest, RunEvent, Usage
from services.files.contracts import FileId
from services.retrieval.contracts import AppRetrievalPolicy, AppRetrievalResult, Requester

ConversationId = NewType("ConversationId", UUID)
RunId = NewType("RunId", UUID)
"""A run id is the id of the message it answers."""
STREAM_START_POSITION = "0-0"
"""Cursor before the first entry of a run's event stream."""

# ---------- records ----------


@dataclass(frozen=True, slots=True)
class Owner:
    """The full owner chain of a conversation; every store call takes it."""

    workspace_id: WorkspaceId
    app_id: AppId
    deployment_id: DeploymentId
    end_user_id: EndUserId


@dataclass(frozen=True, slots=True)
class RunRecord:
    run_id: RunId
    conversation_id: ConversationId
    owner: Owner
    query: str
    variables: Mapping[str, str]
    status: MessageStatus
    answer: str
    error_code: str | None
    sources: tuple["MessageSource", ...] = ()
    """Knowledge given to the model, as stored. From `get_run`: empty when the app hides sources."""
    tool_calls: tuple["ToolCallRecord", ...] = ()
    """Tools the model called for this answer, in call order."""
    attachment_file_ids: tuple[FileId, ...] = ()
    """Uploaded files attached to the message, ordered by position (models read them in a later phase)."""
    parent_run_id: RunId | None = None
    """The run that called this app as a tool; None for a run an end user started."""
    usage: Usage = Usage()
    """What the run used so far: zero until it pauses or ends."""
    latency_ms: int = 0
    """Time spent working so far, without the time spent waiting for approval."""


@dataclass(frozen=True, slots=True)
class NewRun:
    query: str
    variables: Mapping[str, str]
    attachment_file_ids: tuple[FileId, ...] = ()
    parent_run_id: "RunId | None" = None
    """The run that called this app as a tool; None for a run an end user started."""
    id: "RunId | None" = None
    """The id the run gets; None lets the store choose one."""


@dataclass(frozen=True, slots=True)
class MessageSource:
    """A knowledge chunk given to the model for an answer, stored on the message."""

    position: int
    knowledge_base_id: UUID
    document_id: UUID | None
    """None for a record from an external knowledge base (its title is in `document_name`)."""
    document_name: str
    segment_id: UUID | None
    page: int | None
    score: float
    content: str
    segment_position: int | None = None
    """1-based segment position within `document_id`, for `read_document_context`."""
    cited: int | None = None
    """The number the answer cites it with; None when the answer does not use it."""
    cited_at: tuple[int, ...] = ()
    """Where its `[number]` stands in the answer, in characters."""
    heading: str = ""
    """Path of the chunk's section; empty when it has none or the message was stored before headings were kept."""


@dataclass(frozen=True, slots=True)
class Turn:
    query: str
    answer: str
    tool_calls: "tuple[ToolCallRecord, ...]" = ()
    run_id: "RunId | None" = None


@dataclass(frozen=True, slots=True)
class ConversationSummary:
    id: ConversationId
    title: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class StoredMessage:
    run_id: RunId
    query: str
    answer: str
    status: MessageStatus
    error_code: str | None
    sources: tuple[MessageSource, ...]
    created_at: datetime
    tool_calls: tuple["ToolCallRecord", ...] = ()
    questions: tuple["AnsweredQuestion", ...] = ()
    """Answered questions, in the order they were asked."""


@dataclass(frozen=True, slots=True)
class AnsweredQuestion:
    """A question a run asked and how it was answered, as the conversation history shows it (spec P4-01, 11)."""

    kind: InputKind
    message: str
    answer: "InputAnswer"
    options: tuple["InputOption", ...] = ()
    multiple: bool = False
    form: Mapping[str, Any] | None = None
    """The form's schema as the client saw it."""


@dataclass(frozen=True, slots=True)
class ConversationHistory:
    conversation: ConversationSummary
    messages: tuple[StoredMessage, ...]


@dataclass(frozen=True, slots=True)
class ChatConfig:
    """What a run of this app uses: the published prompt (the draft in the playground) and the model."""

    prompt_template: str
    prompt_version: int | None
    """None for a draft: a playground run (spec UI-02), which never waits for approval."""
    provider: str
    model: str
    memory_tokens: int = 32_000
    """The most tokens of earlier conversation the prompt carries."""
    summarize_history: bool = True
    """Whether older turns are summarized instead of only left out."""


@dataclass(frozen=True, slots=True)
class WorkflowWait:
    """The call started a workflow run and goes on when that ends (spec W10-03)."""

    run_id: UUID
    seconds: int
    """After this long the call goes on without the result."""
    stop_with_chat: bool = True
    """Whether stopping the chat meanwhile stops the workflow run too."""


@dataclass(frozen=True, slots=True)
class ToolOutcome:
    """What a tool returns: text for the model, or a stable error code (with optional text for the model).

    `sources` are knowledge chunks the tool found (`search_knowledge`); the run service adds them to
    the message's sources and renumbers their positions, so a tool may leave `position` at 0.
    """

    text: str = ""
    error_code: str | None = None
    sources: tuple["MessageSource", ...] = ()
    wait: WorkflowWait | None = None
    """The call has no result yet: the run pauses, and the same call is made again when the wait is over. Only a
    tool with `waits` returns it."""

    @classmethod
    def ok(cls, text: str, sources: tuple["MessageSource", ...] = ()) -> "ToolOutcome":
        return cls(text=text, sources=sources)

    @classmethod
    def error(cls, code: str, text: str = "") -> "ToolOutcome":
        return cls(text=text, error_code=code)


@dataclass(frozen=True, slots=True)
class ApprovalTerms:
    """Who decides about a call that needs approval, and what happens when nobody does."""

    approver: ToolApprover
    timeout_seconds: int
    on_timeout: ApprovalDecision = ApprovalDecision.REJECT


@dataclass(frozen=True, slots=True)
class InputOption:
    id: str
    label: str


@dataclass(frozen=True, slots=True)
class InputAsk:
    """What a tool asks the person chatting before it goes on (spec P4-01): confirm, choose, or fill a form.

    Invariant: only a built-in tool's form may have `format: "secret"` fields, each naming a registered handler.
    """

    kind: InputKind
    """`CONFIRM`, `CHOOSE`, or `FORM`; never `APPROVAL`."""
    message: str
    asker: InputAsker = InputAsker.TOOL
    options: tuple[InputOption, ...] = ()
    """For `CHOOSE`."""
    multiple: bool = False
    """For `CHOOSE`: whether several options may be chosen."""
    schema: Mapping[str, Any] | None = None
    """For `FORM`: a flat JSON Schema object in MCP's elicitation subset, plus `format: "secret"` strings."""


@dataclass(frozen=True, slots=True)
class InputAnswer:
    """How the person answered. Secret values were taken by their handler and read `"provided"` here."""

    action: InputAction
    content: Mapping[str, Any] | None = None
    """Only with `ACCEPT`: `{"confirmed": true}`, `{"choice": [ids]}`, or the form's values."""
    timed_out: bool = False
    """Nobody answered in time; the action is then `CANCEL`."""

    def for_model(self) -> dict[str, Any]:
        """The answer as the model reads it."""
        told: dict[str, Any] = {"action": self.action.value}
        if self.content is not None:
            told["content"] = dict(self.content)
        if self.timed_out:
            told["reason"] = "timeout"
        return told


@dataclass(frozen=True, slots=True)
class RunTool:
    """A tool offered to the model for one run, defined by our registry, not by the agent library.

    `invoke` receives one call (its id and the model's arguments) and must not raise for expected
    failures: it returns `ToolOutcome.error`. An exception is treated as `tool_error`.
    """

    name: str
    description: str
    parameters: Mapping[str, Any]
    """JSON Schema of the arguments (an object schema)."""
    invoke: Callable[["ToolCall"], ToolOutcome]
    timeout_seconds: float | None = None
    """Overrides the per-call timeout; the run timeout still applies."""
    needs_approval: Callable[[Mapping[str, Any]], bool] | None = None
    """Whether a call with these arguments must be approved first; None for a tool that never asks."""
    approval: ApprovalTerms | None = None
    """Set when `needs_approval` is."""
    label: str | None = None
    """What the chat calls this tool, when the admin set one."""
    asks: Callable[["ToolCall"], "InputAsk | ToolOutcome | None"] | None = None
    """Before a call runs: what it must ask first (`InputAsk`), why it cannot run (`ToolOutcome`), or None to run
    it. Called with the answer once there is one. Cheap and without I/O; None for a tool that never asks."""
    ask_timeout_seconds: int | None = None
    """How long a question of this tool waits; None uses the suggested end-user timeout."""
    admin: AdminToolGroup | None = None
    """Set on admin tools (spec P4-02): how much confirmation a call needs."""
    repeatable: bool = False
    """The same idempotency key never acts twice, so a call whose worker died is made again."""
    waits: bool = False
    """A call may answer with `ToolOutcome.wait`, so it is not made where the run cannot pause. Needs `repeatable`."""


@dataclass(frozen=True, slots=True)
class ToolCall:
    """One call the model made: `call_id` is unique within the run, so (run id, call id) is an idempotency key."""

    call_id: str
    arguments: Mapping[str, Any]
    idempotency_key: str | None = None
    """The same when this call is made again after a crash; for tools whose service accepts one. None outside a run."""
    answer: InputAnswer | None = None
    """What the person answered to this call's question; None when it asked nothing (yet)."""


@dataclass(frozen=True, slots=True)
class PendingCall:
    """A call the agent loop stopped at because it needs approval or an answer."""

    call_id: str
    tool: str
    arguments: Mapping[str, Any]
    ask: InputAsk | None = None
    """What the call asks; None when it waits for approval."""
    wait: WorkflowWait | None = None
    """What the call waits for, when it already started that."""


@dataclass(frozen=True, slots=True)
class DecidedCall:
    """What became of a pending call."""

    call_id: str
    tool: str
    arguments: Mapping[str, Any]
    arguments_hash: str
    """Of the arguments that were shown to the approver; a resumed call with others is refused."""
    refusal: ToolOutcome | None = None
    """Why the call must not be made, with the text for the model; None when it was approved or answered."""
    label: str | None = None
    answer: InputAnswer | None = None
    """For a call that asked something, or waited for a workflow: what it runs again with."""
    started: bool = False
    """The call was already made and only waited for its result."""


@dataclass(frozen=True, slots=True)
class AgentResume:
    """Continues a paused agent loop instead of starting one."""

    state: Mapping[str, Any]
    """`ModelResult.state` of the pause, as the runner returned it."""
    decisions: tuple[DecidedCall, ...]
    """One per pending call of that pause."""


@dataclass(frozen=True, slots=True)
class ToolCallRecord:
    """One tool call of a run, stored on the message (arguments and result are for admins only)."""

    call_id: str
    tool: str
    arguments: Mapping[str, Any]
    status: ToolCallStatus
    result: str
    """What the model received, already cut to the result size limit."""
    error_code: str | None
    latency_ms: int
    label: str | None = None
    """The tool's label when the call was made."""
    position: int = 0
    """How many characters of the answer were written before the call."""


@dataclass(frozen=True, slots=True)
class ModelRequest:
    provider: str
    model: str
    credentials: Mapping[str, str]
    system_prompt: str
    history: list[Turn]
    question: str
    history_summary: str = ""
    """What came before `history`, in short."""
    history_budget: int = 0
    """The most tokens `history` may take; the run service leaves out what does not fit."""
    context_window: int | None = None
    """How many tokens the model accepts. Set: the runner clears older tool results of a run that comes near it."""
    tools: tuple[RunTool, ...] = ()
    max_tool_calls: int | None = None
    """The app's own limit; the runner never goes past the operator's."""
    can_pause: bool = False
    """Whether the run may wait for approval. When it may not, a call that needs approval is refused."""
    resume: AgentResume | None = None
    """When set, `history` and `question` are ignored: they are part of the paused state."""
    temperature: float | None = None
    """Optional override for auxiliary calls such as query rewriting; None uses the provider default."""
    max_tokens: int | None = None
    """Optional output token cap for auxiliary calls; None uses the provider default."""
    timeout_seconds: float | None = None
    """Optional run timeout override in seconds; None uses `ToolLimits.run_timeout_seconds`."""
    should_stop: Callable[[], bool] | None = None
    """Optional stop check while waiting for model or tool events."""


@dataclass(frozen=True, slots=True)
class ToolNotice:
    """Why an attached tool was left out of a run, for admins."""

    code: str
    """`mcp_unavailable`, `missing_credentials`, `not_approved`, `removed`, or `invalid_settings`."""
    subject: str
    """The tool's name; for `mcp_unavailable`, the server's identifier."""


@dataclass(frozen=True, slots=True)
class RunToolset:
    """The tools one run may use."""

    tools: tuple[RunTool, ...] = ()
    notices: tuple[ToolNotice, ...] = ()
    max_tool_calls: int | None = None
    show_activity: bool = True
    """Whether the chat shows the run's tool calls. Approval requests are sent either way."""


@dataclass(frozen=True, slots=True)
class ModelResult:
    usage: Usage
    """Summed over every model request of the run."""
    completed: bool
    """False when the run was stopped before the model finished, or waits for approval."""
    tool_calls: tuple[ToolCallRecord, ...] = ()
    """Calls of this part of the run only: a resumed run does not repeat the earlier ones."""
    pending: tuple[PendingCall, ...] = ()
    """Calls that need approval; when not empty, the run is paused."""
    state: Mapping[str, Any] | None = None
    """JSON the runner needs to continue a paused run; opaque to everyone else."""


@dataclass(frozen=True, slots=True)
class TextChunk:
    text: str


@dataclass(frozen=True, slots=True)
class ToolCallBegan:
    call_id: str
    tool: str
    again: bool = False
    """The call goes on after waiting for its result; it was announced before."""


@dataclass(frozen=True, slots=True)
class ToolCallEnded:
    call_id: str
    tool: str
    status: ToolCallStatus
    error_code: str | None
    sources: tuple[MessageSource, ...] = ()
    """Knowledge chunks the call found, for the message's sources."""


@dataclass(frozen=True, slots=True)
class ToolCallRefused:
    """The model called a tool it was not offered, or sent arguments nobody can read. Never shown in the chat."""

    record: ToolCallRecord


RunnerEvent = TextChunk | ToolCallBegan | ToolCallEnded | ToolCallRefused
"""What the runner reports while a run goes on; the run service turns them into stream events."""


@dataclass(frozen=True, slots=True)
class StoredEvent:
    event_id: str
    """Stream entry id; the client sends it back as `Last-Event-ID`."""
    event: RunEvent


@dataclass(frozen=True, slots=True)
class StartedRun:
    run_id: RunId
    conversation_id: ConversationId
    read_from: str
    """Stream position recorded before the run was queued; read after it to miss nothing."""


# ---------- errors ----------


class ChatError(Exception):
    """Base error of the chat slice. `message` is safe to show to the end user."""

    message = "The chat could not answer."


class ConversationNotFoundError(ChatError):
    message = "This conversation does not exist."


class RunNotFoundError(ChatError):
    message = "This answer does not exist."


class InvalidQuestionError(ChatError):
    message = "The question is empty or too long."


class HistoryDisabledError(ChatError):
    message = "Conversation history is turned off for this chat."


class ChatNotConfiguredError(ChatError):
    """Raised by the worker when the app has no published prompt or no usable model."""

    message = "This chat is not set up yet."


_EMPTY_USAGE = Usage()


class ChatModelError(ChatError):
    def __init__(
        self, kind: ProviderErrorKind, tool_calls: tuple[ToolCallRecord, ...] = (), usage: Usage = _EMPTY_USAGE
    ) -> None:
        self.tool_calls = tool_calls
        self.usage = usage
        super().__init__(kind.value)
        self.kind = kind


class ToolLimitReachedError(ChatError):
    """The model kept calling tools past the run's limit. Carries what happened before the limit."""

    def __init__(self, tool_calls: tuple[ToolCallRecord, ...], usage: Usage) -> None:
        super().__init__("tool_limit_reached")
        self.tool_calls = tool_calls
        self.usage = usage


ERROR_MAP: dict[ProviderErrorKind, tuple[ChatErrorCode, int, str]] = {
    ProviderErrorKind.RATE_LIMIT: (ChatErrorCode.RATE_LIMITED, 429, "The assistant is busy. Try again shortly."),
    ProviderErrorKind.QUOTA: (ChatErrorCode.MODEL_QUOTA_EXCEEDED, 503, "The assistant is unavailable right now."),
    ProviderErrorKind.AUTH: (ChatErrorCode.MODEL_UNAVAILABLE, 503, "The assistant is unavailable right now."),
    ProviderErrorKind.INVALID_REQUEST: (
        ChatErrorCode.MODEL_UNAVAILABLE,
        503,
        "The assistant is unavailable right now.",
    ),
    ProviderErrorKind.CONTEXT_TOO_LONG: (
        ChatErrorCode.CONTEXT_TOO_LONG,
        422,
        "This conversation is too long for the assistant. Start a new one, or send a shorter message.",
    ),
    ProviderErrorKind.UNAVAILABLE: (ChatErrorCode.MODEL_UNAVAILABLE, 503, "The assistant is unavailable right now."),
    ProviderErrorKind.BLOCKED_ADDRESS: (
        ChatErrorCode.MODEL_UNAVAILABLE,
        503,
        "The assistant is unavailable right now.",
    ),
}


# ---------- ports ----------


class ConversationStore(Protocol):
    """Every call is scoped by the full owner chain; another owner's or deployment's ids behave as missing."""

    def start_conversation(
        self, owner: Owner, title: str | None = None, scope: str | None = None
    ) -> ConversationId: ...

    def conversation_exists(self, owner: Owner, conversation_id: ConversationId) -> bool: ...

    def latest_conversation(self, owner: Owner, scope: str | None = None) -> ConversationId | None:
        """The owner's most recently updated conversation in `scope`, if any."""
        ...

    def create_run(self, owner: Owner, conversation_id: ConversationId, run: NewRun) -> RunId: ...

    def get_run(self, owner: Owner, run_id: RunId) -> RunRecord:
        """Raises `RunNotFoundError`. Sources and tool calls are left out when the app hides them from end users."""
        ...

    def is_history_enabled(self, owner: Owner) -> bool: ...

    def list_conversations(self, owner: Owner, limit: int) -> list[ConversationSummary]: ...

    def get_conversation_history(self, owner: Owner, conversation_id: ConversationId) -> ConversationHistory:
        """Raises `ConversationNotFoundError`. Sources and tool calls are left out when the app hides them."""
        ...

    def delete_conversation(self, owner: Owner, conversation_id: ConversationId) -> None:
        """Raises `ConversationNotFoundError`."""
        ...


class NestedRunStore(Protocol):
    """What a run needs to call another app as a tool (spec P3-04): start its run, and know the chain."""

    def start_conversation(self, owner: Owner, title: str | None = None) -> ConversationId: ...

    def create_run(self, owner: Owner, conversation_id: ConversationId, run: NewRun) -> RunId: ...

    def app_chain(self, run_id: RunId) -> tuple[AppId, ...]:
        """The run's app, then the app of the run that called it, and so on up to the run an end user started."""
        ...


@dataclass(frozen=True, slots=True)
class NestedRun:
    """A run of another app, called as a tool from a running run."""

    owner: Owner
    """The called app's hidden `app_tool` deployment and its technical end user."""
    question: str
    parent_run_id: RunId


@dataclass(frozen=True, slots=True)
class NestedAnswer:
    run_id: RunId
    status: MessageStatus
    answer: str
    error_code: str | None
    sources: tuple[MessageSource, ...]


class RunStore(Protocol):
    """Worker-side access to a run by id. The id comes from the queue; the owner chain is read from the row."""

    def load(self, run_id: RunId) -> RunRecord | None: ...

    def claim(self, run_id: RunId) -> bool:
        """Move PENDING → RUNNING with a conditional write. False if another worker claimed it or it ended."""
        ...

    def history(self, run: RunRecord, limit: int, *, after: RunId | None = None, settled: bool = False) -> list[Turn]:
        """The newest succeeded turns of the run's conversation, oldest first; only those later than `after`.

        `settled` leaves out turns later than a run that has not ended yet, which may still succeed.
        """
        ...

    def finish(self, run_id: RunId, status: MessageStatus, answer: str, result: "RunOutcome") -> None:
        """Write the terminal state and drop the run's paused state. Only a RUNNING run can finish."""
        ...


@dataclass(frozen=True, slots=True)
class RunOutcome:
    usage: Usage
    latency_ms: int
    error_code: str | None = None
    provider: str | None = None
    model: str | None = None
    prompt_version: int | None = None
    sources: tuple[MessageSource, ...] = ()
    tool_calls: tuple[ToolCallRecord, ...] = ()
    tool_notices: tuple[ToolNotice, ...] = ()


@dataclass(frozen=True, slots=True)
class NewPause:
    """Everything stored when a run starts to wait."""

    run: RunRecord
    answer: str
    """The text so far."""
    outcome: RunOutcome
    """The run so far: usage, sources, tool calls, and what it runs with."""
    agent_state: Mapping[str, Any]
    system_prompt: str
    show_sources: bool
    calls: tuple[tuple[PendingCall, RunTool], ...]
    """Each waiting call with its tool: one that asks something, or one whose `approval` terms are set."""


@dataclass(frozen=True, slots=True)
class PausedRun:
    """A waiting run whose requests are all decided, claimed by this worker."""

    run: RunRecord
    """As stored at the pause, now `running`."""
    agent_state: Mapping[str, Any]
    system_prompt: str
    provider: str
    model: str
    prompt_version: int
    show_sources: bool
    decisions: tuple[DecidedCall, ...]
    attempts: int
    """1 for the first worker that continues this pause; more when earlier ones died."""


class RunPauses(Protocol):
    """Waiting for approval, seen from a run (spec P3-07)."""

    def pause(self, pause: NewPause) -> tuple[InputRequest, ...]:
        """In one transaction: store the state and one request per call, and move RUNNING → WAITING.

        Empty when the run is not running any more; nothing is stored then.
        """
        ...

    def claim(self, run_id: RunId) -> PausedRun | None:
        """Move WAITING → RUNNING when every request is decided; also takes over from a worker that died.

        None when there is nothing to continue. The caller holds the run's `RunLock`.
        """
        ...

    def cancel(self, run_id: RunId) -> bool:
        """End a waiting run as stopped: cancel its requests, drop its state, publish `stopped`.

        False when the run is not waiting.
        """
        ...

    def cancel_conversation(self, conversation_id: ConversationId) -> None:
        """`cancel` every waiting run of a conversation that is about to be deleted."""
        ...

    def answered_questions(self, run_ids: Sequence[RunId]) -> Mapping[RunId, tuple[AnsweredQuestion, ...]]:
        """The answered questions of runs the caller already read as their owner."""
        ...


class RunLock(Protocol):
    def hold(self, run_id: RunId) -> AbstractContextManager[bool]:
        """Whether this worker now holds the run. The lock expires on its own after its worker died."""
        ...


class RefusalLog(Protocol):
    def call_refused(self, run: RunRecord, call: ToolCallRecord) -> None:
        """Record in the audit log a call the agent loop refused on its own."""
        ...


class RunToolsets(Protocol):
    def open(self, run: RunRecord, requester: Requester) -> AbstractContextManager[RunToolset]:
        """The tools the run's app offers, usable until the context closes.

        Never raises for a tool that cannot run: it is left out and named in `notices`.
        """
        ...


class ChatConfigSource(Protocol):
    def resolve(self, owner: Owner) -> ChatConfig:
        """The app's published prompt and its model. On the app's `playground` deployment, the app's draft
        prompt instead (spec UI-02).

        Raises `ChatNotConfiguredError` when either is missing or the draft is blank.
        """
        ...


class KnowledgeRetriever(Protocol):
    def retrieval_policy(self, workspace_id: WorkspaceId, app_id: AppId) -> AppRetrievalPolicy:
        """Whether automatic retrieval or agent-driven tools run for `app_id`."""
        ...

    def retrieve_for_app(
        self, workspace_id: WorkspaceId, app_id: AppId, requester: Requester, query: str
    ) -> AppRetrievalResult:
        """Chunks from the app's knowledge bases."""
        ...


@dataclass(frozen=True, slots=True)
class StoredSummary:
    text: str
    covered_until: RunId
    """The newest turn the summary replaces."""
    input_tokens: int = 0
    output_tokens: int = 0
    """What all summaries of this conversation used so far."""


class SummaryStore(Protocol):
    """One summary per conversation."""

    def get(self, run: RunRecord) -> StoredSummary | None: ...

    def save(self, run: RunRecord, summary: StoredSummary, replaces: RunId | None) -> bool:
        """False when the stored summary no longer covers exactly up to `replaces` (None: when there is one)."""
        ...


@dataclass(frozen=True, slots=True)
class WrittenSummary:
    text: str
    input_tokens: int
    output_tokens: int


class ConversationSummarizer(Protocol):
    def summarize(
        self,
        config: ChatConfig,
        credentials: Mapping[str, str],
        turns: Sequence[Turn],
        *,
        previous: str,
        max_tokens: int,
    ) -> WrittenSummary:
        """One text that replaces `previous` and `turns`, about `max_tokens` long. Raises `ChatModelError`."""
        ...


class CompactionQueue(Protocol):
    def enqueue_compaction(self, run_id: RunId) -> None:
        """Queue summarizing the conversation of a finished run."""
        ...


class ModelWindows(Protocol):
    def window(self, workspace_id: WorkspaceId, provider: str, model: str) -> int:
        """How many tokens the model accepts at once; a careful guess when nobody knows."""
        ...


class ModelCredentials(Protocol):
    def get(self, workspace_id: WorkspaceId, provider: str) -> Mapping[str, str]:
        """Decrypted credentials. Raises `ChatNotConfiguredError` when the provider has none."""
        ...


class ChatModelRunner(Protocol):
    def run(self, request: ModelRequest, sink: Callable[[RunnerEvent], bool]) -> ModelResult:
        """Run the agent loop: stream text, call `request.tools` when the model asks, answer.

        `sink` gets every text chunk and tool call start and end, in order, and returns False to stop
        early. Tool results reach the model spotlighted and cut to the result size limit; a failing
        tool is reported to the model, never raised.

        Raises `ChatModelError` for provider failures and `ToolLimitReachedError` past the tool limit.
        """
        ...


class RunEventStream(Protocol):
    def position(self, run_id: RunId) -> str:
        """The id of the latest entry, or the start position when the stream is empty."""
        ...

    def publish(self, run_id: RunId, event: RunEvent) -> str: ...

    def read(self, run_id: RunId, after: str, block_ms: int) -> list[StoredEvent]: ...


class RunEventWaiter(Protocol):
    async def wait(self, run_id: RunId, after: str, block_ms: int) -> list[StoredEvent]:
        """Events after `after`, waiting up to `block_ms` for the first one without holding a thread."""
        ...


class StopFlags(Protocol):
    def request_stop(self, run_id: RunId) -> None: ...

    def is_stop_requested(self, run_id: RunId) -> bool: ...


class MessageGate(Protocol):
    def check_message(self, owner: Owner, *, api_key_id: UUID | None = None) -> None:
        """Admit one more message from `owner`, or raise `RateLimitedError` / `TooManyActiveRunsError`."""
        ...


class RunQueue(Protocol):
    def enqueue(self, run_id: RunId) -> None:
        """Queue the run for a worker. Duplicate deliveries are harmless: workers claim runs."""
        ...


class ResumeQueue(Protocol):
    def enqueue_resume(self, run_id: RunId) -> None:
        """Queue a waiting run whose requests are decided. Duplicate deliveries are harmless."""
        ...
