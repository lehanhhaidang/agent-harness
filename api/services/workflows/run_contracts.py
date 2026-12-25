"""Records, ports, and errors of workflow runs (spec P4-05, items 11-15).

Invariants:
- A run keeps the graph it started with, so a later publish or edit never changes it.
- Each node runs at most once per run (one node-run row per run and node key). A node found `running` when a worker
  takes the run over is run again, except a Tool node, whose outcome is then unknown: it fails rather than act twice.
- A run ends once: `finish` is a conditional write from `running`.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, NewType, Protocol
from uuid import UUID

from enums.workflows import NodeRunStatus, RunTrigger, WorkflowRunStatus
from libs.caller import AccountId, WorkspaceId
from services.channels.contracts import LinkButton, ValueButton
from services.workflows.contracts import WorkflowId, WorkflowsError
from services.workflows.reports import Report

WorkflowRunId = NewType("WorkflowRunId", UUID)

TERMINAL = frozenset(
    {WorkflowRunStatus.SUCCEEDED, WorkflowRunStatus.FAILED, WorkflowRunStatus.STOPPED, WorkflowRunStatus.SKIPPED}
)
SILENT = frozenset({RunTrigger.TEST, RunTrigger.ERROR})
"""Runs whose failure starts no error handler: tests, and the handlers themselves."""

# ---------- records ----------


@dataclass(frozen=True, slots=True)
class NewRun:
    workflow_id: WorkflowId
    version: int | None
    """None for a test run of the draft."""
    trigger: RunTrigger
    graph: Mapping[str, Any]
    start: Mapping[str, Any]
    """The Start node's outputs: `inputs`, `body`, `time`, `trigger`, `caller`."""
    started_by: AccountId | None
    execution: Mapping[str, Any] = field(default_factory=dict)
    reserved_id: WorkflowRunId | None = None
    skipped: str | None = None
    """Why this scheduled run never starts; it is stored as `skipped`, only for the history."""
    report: Report | None = None
    """What to tell a conversation when the run ends."""


class AlreadyQueuedError(Exception):
    """The same request was accepted in another transaction."""


@dataclass(frozen=True, slots=True)
class RunSummary:
    id: "WorkflowRunId"
    workflow_id: WorkflowId
    version: int | None
    trigger: RunTrigger
    status: WorkflowRunStatus
    started_by: AccountId | None
    created_at: datetime
    finished_at: datetime | None
    working_ms: int
    """Time spent running nodes, without time spent waiting."""
    error_code: str | None
    input_tokens: int = 0
    """Tokens of all its steps. Filled where runs are shown, not for the worker."""
    output_tokens: int = 0


@dataclass(frozen=True, slots=True)
class RunFilter:
    """Which runs to list; None means any."""

    status: WorkflowRunStatus | None = None
    trigger: RunTrigger | None = None
    error_code: str | None = None
    since: datetime | None = None


@dataclass(frozen=True, slots=True)
class RunRecord:
    summary: RunSummary
    workspace_id: WorkspaceId
    graph: Mapping[str, Any]
    start: Mapping[str, Any]
    outputs: Mapping[str, Any]
    """What the End nodes reached returned, merged."""
    error_message: str | None
    stop_requested: bool
    execution: Mapping[str, Any] = field(default_factory=dict)
    report: Report | None = None
    """What a conversation still has to be told."""


@dataclass(frozen=True, slots=True)
class NodeRun:
    key: str
    status: NodeRunStatus
    handle: str | None
    """The output handle it finished on."""
    inputs: Mapping[str, Any]
    """Its settings with the variables filled in."""
    outputs: Mapping[str, Any]
    error_code: str | None
    error_message: str | None
    attempts: int
    started_at: datetime | None
    finished_at: datetime | None
    input_tokens: int = 0
    output_tokens: int = 0
    ports: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class StoredResult:
    """What a node gave in an earlier test of the draft."""

    run_id: UUID
    signature: str
    """The settings that made it (see `testing.signature`)."""
    skipped: bool
    ports: Mapping[str, Mapping[str, Any]]
    started_at: datetime
    finished_at: datetime


@dataclass(frozen=True, slots=True)
class NodeState:
    """A node run without its data, cheap enough to read every second."""

    key: str
    status: NodeRunStatus
    handle: str | None
    items: Mapping[str, int]
    """How many items left each port."""
    attempts: int
    error_code: str | None
    started_at: datetime | None
    finished_at: datetime | None


@dataclass(frozen=True, slots=True)
class NodeResult:
    outputs: Mapping[str, Any]
    handle: str
    input_tokens: int = 0
    output_tokens: int = 0
    ports: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)

    def item_counts(self) -> dict[str, int]:
        """Items per port: the length of the port's list, or 1 for a step that returns a single result."""
        return {port: _count(data) for port, data in (self.ports or {self.handle: self.outputs}).items()}


def _count(data: Mapping[str, Any]) -> int:
    lists = (data[name] for name in ("items", "results", "passages") if isinstance(data.get(name), list))
    return next((len(rows) for rows in lists), 1)


@dataclass(frozen=True, slots=True)
class ModelAnswer:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True, slots=True)
class Passage:
    document: str
    text: str
    score: float


@dataclass(frozen=True, slots=True)
class RunLimits:
    max_items: int
    """Items one For-each may run, or rows one step may ask a model about one by one."""
    max_working_seconds: int
    max_queued: int
    """Runs of one workflow that may wait in the queue."""
    retry_seconds: int = 10
    """Pause before the second attempt; it doubles with each further one."""
    retry_max_seconds: int = 300
    send_retry_seconds: tuple[int, ...] = (10, 60, 300)
    """Waits before each retry of a message its platform may accept later."""
    retention_days: Callable[[], int] = lambda: 30
    webhook_calls_per_minute: int = 30
    max_body_bytes: int = 16 * 1024 * 1024
    """The data of one step, or of a webhook call."""
    reuse_runs: int = 20
    """How many of an admin's last tests are searched for results to use again."""
    requeue_after_seconds: int = 300
    """How long a run may stay `queued` before it is sent to the queue again."""


@dataclass(frozen=True, slots=True)
class StartRequest:
    inputs: Mapping[str, Any] = field(default_factory=dict)
    body: Mapping[str, Any] | None = None
    test: bool = False
    """Run the draft instead of the published version."""
    message: str | None = None
    """What a person would have written to the workflow's bot, for a test."""


NO_CALLER: Mapping[str, Any] = {"agent_id": None, "user_id": None, "attributes": {}}
"""`start.caller` of a run that no agent started."""


@dataclass(frozen=True, slots=True)
class AgentStart:
    """An agent starts the workflow as a tool (spec W10-02). All but `inputs` comes from stored run state."""

    workspace_id: WorkspaceId
    workflow_id: WorkflowId
    reserved_id: WorkflowRunId
    """The same for the same call, so that a repeated call finds its run."""
    inputs: Mapping[str, Any]
    """What the model gave; checked against the Start fields."""
    caller: Mapping[str, Any]
    """`start.caller`: who chats, as in `NO_CALLER`."""
    chain: tuple[str, ...]
    """Ids of the agents and workflows that led here."""
    origin: Mapping[str, str]
    """What the run's page shows about the call: the agent, and the conversation when admins can open it."""
    report: Report | None = None
    """What to tell the conversation when the run ends."""


@dataclass(frozen=True, slots=True)
class ClientStart:
    """A server starts the workflow with an API key (spec W10-09). All but `inputs` comes from the admitted key."""

    workspace_id: WorkspaceId
    workflow_id: WorkflowId
    trigger: RunTrigger
    reserved_id: WorkflowRunId | None
    """The same for a repeated call; None when every call is a new run."""
    inputs: Mapping[str, Any]
    caller: Mapping[str, Any]
    client: Mapping[str, str]
    """Kept with the run, to tell whose it is."""


@dataclass(frozen=True, slots=True)
class ChatStart:
    """A message to the workflow's bot starts it (spec W10-10)."""

    workspace_id: WorkspaceId
    workflow_id: WorkflowId
    reserved_id: WorkflowRunId
    """The same for the same message."""
    message: Mapping[str, Any]
    """`start.message`."""
    caller: Mapping[str, Any]
    report: Report
    """How the message is answered when the run ends."""


@dataclass(frozen=True, slots=True)
class ClientRun:
    status: WorkflowRunStatus
    outputs: Mapping[str, Any]
    message: str | None
    """As in `AgentResult`."""
    client: Mapping[str, str]
    """Empty for a run that no API key started."""


@dataclass(frozen=True, slots=True)
class AgentResult:
    """How a run an agent started stands, as far as the model may know."""

    status: WorkflowRunStatus
    outputs: Mapping[str, Any]
    """What the End step gives; empty until the run succeeded."""
    message: str | None = None
    """The message of the Stop and Error step that ended the run. Other failures may name internal things, so they
    stay with admins."""


# ---------- ports ----------


class ConversationWriter(Protocol):
    def post(self, workspace_id: WorkspaceId, conversation_id: UUID, message_id: UUID, text: str) -> None:
        """Add a message of the agent to a conversation, unless it is gone. Safe to repeat with one `message_id`."""
        ...


class ChatAnswering(Protocol):
    def finish(self, chat_run_id: UUID, text: str, *, succeeded: bool) -> None:
        """Answer the message a run was started by. Safe to repeat."""
        ...


@dataclass(frozen=True, slots=True)
class ReplyTarget:
    """Where a Reply step's message goes."""

    connection_id: UUID | None
    """None outside chat apps: the message is only added to the conversation."""
    chat: str


class WorkflowChats(Protocol):
    def target(self, workspace_id: WorkspaceId, conversation_id: UUID) -> ReplyTarget | None:
        """None when the conversation is gone, its bot is off, or the person may no longer write to it."""
        ...

    def keep(self, workspace_id: WorkspaceId, conversation_id: UUID, message_id: UUID, text: str) -> None:
        """Add the text to the conversation without sending it. Safe to repeat with one `message_id`."""
        ...

    def say(self, run_id: UUID, workspace_id: WorkspaceId, conversation_id: UUID, message_id: UUID, text: str) -> None:
        """Say it outside chat apps: as part of the answer the run still owes, else like `keep`."""
        ...

    def asked(self, run_id: UUID) -> None:
        """The run now waits for the person: outside chat apps the answer it owed ends here."""
        ...


@dataclass(frozen=True, slots=True)
class PinOwner:
    workspace_id: WorkspaceId
    workflow_id: WorkflowId
    account_id: AccountId


@dataclass(frozen=True, slots=True)
class Pin:
    key: str
    handle: str
    signature: str
    outputs: dict[str, Any]
    updated_at: datetime
    source_run_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class Attempt:
    key: str
    attempt: int
    source: str
    status: NodeRunStatus
    inputs: dict[str, Any]
    outputs: dict[str, Any]
    ports: dict[str, dict[str, Any]]
    started_at: datetime
    finished_at: datetime | None
    error_code: str | None
    error_message: str | None


class Resolution(StrEnum):
    CONFIRMED = "confirmed"
    RETRY_ALLOWED = "retry_allowed"


@dataclass(frozen=True, slots=True)
class UnknownAction:
    run_id: WorkflowRunId
    key: str
    at: datetime


class WorkflowRunStore(Protocol):
    """Runs and their node runs. Calls from the Admin UI are scoped by `workspace_id`; the worker reaches a run by
    the id it got from the queue."""

    def unresolved(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> list[UnknownAction]: ...

    def reconcile(
        self, workspace_id: WorkspaceId, run_id: WorkflowRunId, key: str, resolution: dict[str, Any]
    ) -> bool: ...

    def attempts(self, workspace_id: WorkspaceId, run_id: WorkflowRunId) -> list[Attempt]: ...

    def pins(self, owner: PinOwner) -> list[Pin]: ...

    def latest_results(self, owner: PinOwner, runs: int) -> dict[str, StoredResult]:
        """The newest usable result of each node, from the account's own last `runs` tests of the draft."""
        ...

    def put_pin(self, owner: PinOwner, pin: Pin) -> None: ...

    def delete_pin(self, owner: PinOwner, key: str, handle: str) -> None: ...

    def due(self, now: datetime, limit: int) -> list[WorkflowRunId]: ...

    def requeue(self, before: datetime, limit: int) -> list[WorkflowRunId]:
        """Runs still `queued` and untouched since `before`: their queue message was lost. Marks them touched, so
        each is returned once per interval."""
        ...

    def create(self, workspace_id: WorkspaceId, new: NewRun) -> WorkflowRunId: ...

    def count_queued(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> int: ...

    def get(self, workspace_id: WorkspaceId, run_id: WorkflowRunId) -> RunRecord:
        """Raises `RunNotFoundError`."""
        ...

    def load(self, run_id: WorkflowRunId) -> RunRecord | None: ...

    def recent(
        self, workspace_id: WorkspaceId, workflow_id: WorkflowId, wanted: RunFilter, limit: int
    ) -> list[RunSummary]:
        """Newest first."""
        ...

    def node_runs(self, run_id: WorkflowRunId, prefix: str | None = None) -> list[NodeRun]:
        """All of them; or with a container pass's prefix (`each:3:`) that pass's steps; or with an empty prefix the
        steps outside containers."""
        ...

    def node_states(self, run_id: WorkflowRunId) -> list[NodeState]:
        """The same nodes as `node_runs`, without reading their data."""
        ...

    def node_run(self, run_id: WorkflowRunId, key: str) -> NodeRun | None: ...

    def mark_running(self, run_id: WorkflowRunId) -> bool:
        """`queued` or `running` becomes `running`; False when the run ended."""
        ...

    def begin_node(self, run: RunRecord, key: str, inputs: Mapping[str, Any]) -> None:
        """Write the node run as `running` (one row per run and key) and count the attempt."""
        ...

    def rerun_node(self, run_id: WorkflowRunId, key: str) -> None:
        """A node that waited runs again: `running`, keeping what it stored, without counting an attempt."""
        ...

    def wait_node(self, run_id: WorkflowRunId, key: str, waiting_on: UUID | None, outputs: Mapping[str, Any]) -> None:
        """The node and its run wait on an agent run, a request, or a time, in one transaction."""
        ...

    def retry_node(self, run_id: WorkflowRunId, key: str, error: "NodeFailedError", outputs: Mapping[str, Any]) -> None:
        """End the attempt as failed, and let the node and its run wait for the next, in one transaction."""
        ...

    def run_waiting_on(self, waiting_on: UUID) -> WorkflowRunId | None:
        """The waiting run whose node waits on `waiting_on`."""
        ...

    def overdue_parents(self, limit: int) -> list[WorkflowRunId]:
        """Waiting runs that should have moved on: the sub-workflow run they wait on ended, or they were asked to
        stop just as they began to wait."""
        ...

    def open_children(self, run_id: WorkflowRunId) -> list[WorkflowRunId]:
        """Sub-workflow runs that a step of the run waits on, or waited on when the run ended, and that have not
        ended."""
        ...

    def waited_on(self, run_id: WorkflowRunId) -> dict[str, UUID]:
        """What each open step waits on, by step key; also for steps closed because their run ended."""
        ...

    def progress_node(self, run_id: WorkflowRunId, key: str, outputs: Mapping[str, Any]) -> None:
        """Store a For-each's results so far."""
        ...

    def reply(self, run_id: WorkflowRunId, step: str, reply: "Reply") -> bool:
        """Store the run's answer. The first one stays; False when another step gave it."""
        ...

    def replied(self, run_id: WorkflowRunId) -> "Reply | None": ...

    def finish_node(self, run_id: WorkflowRunId, key: str, result: NodeResult) -> None: ...

    def fail_node(self, run_id: WorkflowRunId, key: str, error: "NodeFailedError", handle: str | None) -> None: ...

    def skip_nodes(self, run: RunRecord, keys: Sequence[str]) -> None: ...

    def add_working_ms(self, run_id: WorkflowRunId, ms: int) -> None: ...

    def finish(
        self,
        run_id: WorkflowRunId,
        status: WorkflowRunStatus,
        outputs: Mapping[str, Any],
        error: "NodeFailedError | None" = None,
        *,
        release: bool = False,
    ) -> bool:
        """End an open run and its open steps, in one transaction; False when it already ended. A failure not in
        `SILENT` is stored as `notify_pending`.
        Settles the run's claims as `settle_claims` does."""
        ...

    def settle_claims(self, run_id: WorkflowRunId, status: WorkflowRunStatus, *, release: bool) -> None:
        """Pending claims of an ended run: confirmed when it succeeded, else deleted with `release` (nothing was
        done, so the items may come again) or marked uncertain. Safe to repeat."""
        ...

    def unnotified(self, before: datetime, limit: int) -> list[WorkflowRunId]:
        """Runs that ended before `before` and are still `notify_pending`, oldest first."""
        ...

    def mark_notified(self, run_id: WorkflowRunId) -> None: ...

    def request_report(self, run_id: WorkflowRunId, report: Report) -> bool:
        """Have a run that has not ended report. True when it will, or already did; False when it ended before."""
        ...

    def set_report(self, run_id: WorkflowRunId, report: Report) -> None:
        """Change what a run still has to report."""
        ...

    def answering(self, run_id: WorkflowRunId) -> tuple[WorkflowRunId, Report] | None:
        """The run that answers a chat message for this one: itself, or the one whose child it is; and its report."""
        ...

    def run_for_chat(self, chat_run_id: UUID) -> tuple[WorkspaceId, WorkflowRunId] | None:
        """The run that still has to answer a chat message."""
        ...

    def unreported(self, before: datetime, limit: int) -> list[WorkflowRunId]:
        """Runs that ended before `before` and still have to report."""
        ...

    def mark_reported(self, run_id: WorkflowRunId) -> None: ...

    def has_open(self, workflow_id: WorkflowId) -> bool:
        """Whether a run of the workflow is queued, running, or waiting."""
        ...

    def forget_before(self, cutoff: datetime) -> int:
        """Delete runs that ended before `cutoff`; returns how many."""
        ...

    def request_stop(self, workspace_id: WorkspaceId, run_id: WorkflowRunId) -> None:
        """Raises `RunNotFoundError`. A queued or waiting run stops at once, with its open steps; a running one
        after its current node."""
        ...


@dataclass(frozen=True, slots=True)
class Reply:
    """What the caller of a waiting webhook gets."""

    status: int
    headers: Mapping[str, str]
    respond_with: str
    """`json`, `text`, or `empty`."""
    body: Any


class RunQueue(Protocol):
    def enqueue(self, run_id: WorkflowRunId) -> None: ...


class RunLock(Protocol):
    def hold(self, run_id: WorkflowRunId) -> Any:
        """A context manager giving whether this worker now holds the run."""
        ...


class WorkflowModels(Protocol):
    def complete(
        self, workspace_id: WorkspaceId, model: Mapping[str, str], instructions: str, message: str
    ) -> ModelAnswer:
        """One model answer. Raises `NodeFailedError` (`model_not_configured`, `model_unavailable`, ...)."""
        ...


class WorkflowTools(Protocol):
    def call(
        self, workspace_id: WorkspaceId, run_id: WorkflowRunId, tool: str, arguments: Mapping[str, Any], key: str
    ) -> str:
        """Call a workspace tool with the idempotency key `key` and record it in the audit log. Returns its text.

        Raises `NodeFailedError` with the tool's error code."""
        ...


@dataclass(frozen=True, slots=True)
class KnowledgeSearch:
    """Caller-side retrieval options for a Workflow Knowledge node."""

    knowledge_base_ids: Sequence[str]
    query: str
    top_k: int = 5
    method: str = "hybrid"
    fusion_mode: str = "rrf"
    vector_weight: float = 0.7
    score_threshold: float | None = None
    rerank_enabled: bool = False
    rerank_provider: str | None = None
    rerank_model: str | None = None


class WorkflowKnowledge(Protocol):
    def search(self, workspace_id: WorkspaceId, request: KnowledgeSearch) -> list[Passage]:
        """Passages of the bases, best first. Raises `NodeFailedError` (`knowledge_base_not_found`)."""
        ...


# ---------- errors ----------


FINAL_CODES = frozenset(
    {
        "tool_outcome_unknown",
        "delivery_outcome_unknown",
        "forbidden",
        "approval_required",
        "invalid_inputs",
        "variable_missing",
        "mark_value_invalid",
        "mark_mode_changed",
    }
)
"""Failures another attempt cannot fix, or must not risk."""


class NodeFailedError(Exception):
    """A node could not finish. `code` is stable; `message` is safe to show to the admin.

    `retryable` says whether trying again may help and cannot repeat an action; by default the code decides.
    `outputs` is what the step had done by then, kept with its failure."""

    def __init__(
        self,
        code: str,
        message: str = "",
        *,
        retryable: bool | None = None,
        retry_after_seconds: int | None = None,
        outputs: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(code)
        self.outputs = outputs
        self.retryable = code not in FINAL_CODES if retryable is None else retryable
        self.retry_after_seconds = retry_after_seconds
        self.code = code
        self.message = message or code.replace("_", " ").capitalize() + "."


class HttpFailedError(NodeFailedError):
    """A web request failed. `may_have_acted` is False only when the service surely did nothing: it was never
    reached, or it turned the request away unread (429)."""

    def __init__(
        self, message: str, *, may_have_acted: bool, status: int | None = None, code: str = "", **retry: Any
    ) -> None:
        super().__init__(code or ("request_failed" if status is None else "http_status"), message, **retry)
        self.may_have_acted = may_have_acted
        self.status = status


class RunNotFoundError(WorkflowsError):
    message = "This run does not exist."


class TooManyRunsError(WorkflowsError):
    message = "This workflow already has many runs waiting. Try again when some have finished."


class WebhookNotFoundError(WorkflowsError):
    """Unknown token, or a workflow that is off, unpublished, or has no webhook or form: the same answer for all."""

    message = "Not found."


class WebhookBodyError(WorkflowsError):
    message = "The body must be a JSON object of at most 256 KB."


@dataclass(frozen=True, slots=True)
class PublicForm:
    title: str
    description: str
    fields: Mapping[str, Any]


class InvalidInputsError(WorkflowsError):
    message = "The inputs do not match the workflow's Start fields."


# ---------- waiting for agents and people (spec P4-05, items 5, 9, and 12) ----------


class SendLaterError(Exception):
    """A send the platform may accept later (no connection, rate limited); retried after a wait (spec P4-08)."""

    def __init__(self, message: str, retry_after_seconds: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.retry_after_seconds = retry_after_seconds


@dataclass(frozen=True, slots=True)
class SendDraft:
    """What a Send step says, before the platform's limits split it."""

    text: str
    markdown: bool = True
    mention_everyone: bool = False
    files: tuple[tuple[str, bytes], ...] = ()
    as_photo: bool = False
    caption: bool = False
    silent: bool = False
    buttons: tuple[tuple[LinkButton | ValueButton, ...], ...] = ()
    """In rows."""


class WorkflowChannels(Protocol):
    def compose(self, workspace_id: WorkspaceId, connection_id: str, draft: SendDraft) -> list[Any]:
        """The messages `draft` becomes on the connection's platform. Raises `NodeFailedError`
        (`connection_not_found`, `photo_invalid`, `button_invalid`)."""
        ...

    def replace(self, workspace_id: WorkspaceId, connection_id: str, chat: str, message_id: str, message: Any) -> None:
        """Change a message sent before to a composed one. Safe to repeat. Raises as `send`, except that no answer
        in time is `SendLaterError`."""
        ...

    def send(self, workspace_id: WorkspaceId, connection_id: str, chat: str, message: Any) -> str:
        """Send one prepared message; returns its id. Raises `SendLaterError`, or `NodeFailedError` for a refusal
        (`send_refused`, `connection_broken`) or an unknown outcome (`delivery_outcome_unknown`)."""
        ...


class NodeWaitingError(Exception):
    """The node waits for an agent run or a person; the run waits too and holds no worker."""

    def __init__(self, waiting_on: UUID, outputs: Mapping[str, Any], then: Callable[[], None] | None = None) -> None:
        super().__init__(str(waiting_on))
        self.waiting_on = waiting_on
        self.outputs = dict(outputs)
        self.then = then
        """Done once the wait is stored, such as queueing the agent run, so that its end cannot come first."""


@dataclass(frozen=True, slots=True)
class AgentState:
    finished: bool
    answer: str = ""
    sources: tuple[str, ...] = ()
    """Names of the documents the answer used."""
    error_code: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True, slots=True)
class DefinedAgent:
    """An agent defined in a node: a hidden agent of the workflow."""

    workflow_id: WorkflowId
    node_key: str
    model: Mapping[str, str]
    instructions: str
    tools: tuple[tuple[str, str], ...]
    """Each tool's name and mode, `allow` or `approval`."""


class WorkflowAgents(Protocol):
    def defined(self, workspace_id: WorkspaceId, agent: DefinedAgent) -> UUID:
        """The hidden agent for `agent`, created or brought up to date. Raises `NodeFailedError`."""
        ...

    def create(self, workspace_id: WorkspaceId, agent_id: UUID, message: str, run_id: UUID) -> UUID:
        """A run of the agent on its hidden `workflow` channel, not queued yet; returns its id.

        `run_id` is that id. When a run with it exists, nothing is created.

        Raises `NodeFailedError` (`agent_not_found`)."""
        ...

    def launch(self, chat_run_id: UUID) -> None:
        """Queue the run `create` made."""
        ...

    def state(self, chat_run_id: UUID) -> AgentState: ...

    def stop(self, chat_run_id: UUID) -> None:
        """Ask the agent's run to stop: it does at its next check, or at once while it waits for a person. Does
        nothing once it ended. Safe to repeat."""
        ...


ASKS_THE_PERSON = "reply"
ASKS_BY_MAIL = "mail"
"""The kind of a question to the person chatting; admins decide every other kind."""
CHAT_RESTARTED = "chat_restarted"
"""The error of a Reply step whose question the person left with `/new`."""


@dataclass(frozen=True, slots=True)
class NewRequest:
    id: UUID
    """Chosen by the caller, so that asking again after a crash finds the first request."""
    run_id: WorkflowRunId
    node_key: str
    kind: str
    """`approval`, `confirm`, `choose`, `form`, or `tool` (a Tool step in Needs approval mode)."""
    message: str
    details: Mapping[str, Any]
    """Options, form fields, or the tool and its arguments."""
    expires_at: datetime
    conversation_id: UUID | None = None
    """Where the person was asked; None for a question to the admins."""


@dataclass(frozen=True, slots=True)
class RequestState:
    status: str
    """`pending`, `answered`, `declined`, or `expired`."""
    answer: Mapping[str, Any] | None
    decided_by: str | None


class WorkflowRequests(Protocol):
    def create(self, workspace_id: WorkspaceId, new: NewRequest) -> UUID:
        """Returns `new.id`. When that request exists, it stays as it is."""
        ...

    def state(self, request_id: UUID) -> RequestState: ...
