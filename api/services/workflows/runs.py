"""Starting, following, and stopping workflow runs, and the worker that moves a run along (spec P4-05, 11-15).

A run is moved by one worker at a time (`RunLock`). The worker runs one ready node after another, storing each
node's result as it ends, so a worker that dies leaves a run another worker can continue after the last stored node.
"""

import json
import random
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import partial
from typing import Any
from uuid import UUID, uuid4, uuid5

from domain.inputs.forms import InputProblemError, check_values
from domain.workflows.chat import NO_MESSAGE, ChatTrigger, chat_trigger, message_of
from domain.workflows.checks import publish_problems
from domain.workflows.collections import CollectionContext, CollectionError, FilterSettings, filter_rows
from domain.workflows.graph import (
    ERROR,
    ON_ERROR_BRANCH,
    OUT,
    Graph,
    GraphShapeError,
    Node,
    children,
    dump,
    outer,
    parse,
)
from domain.workflows.nodes import REGISTRY, can_fail, can_retry, effect_of, is_container, producers, response_seconds
from domain.workflows.scheduling import Finished, next_nodes
from domain.workflows.service_catalog import SERVICES
from domain.workflows.values import VariableMissingError, all_or_any, evaluate_rule, fill, fill_all, resolve
from enums.audit import AuditAction, AuditActor
from enums.workflows import Effect, NodeRunStatus, NodeType, RunTrigger, WorkflowRunStatus
from libs.caller import AdminCaller, WorkspaceId
from libs.rate_limits import RATE_LIMIT_WINDOW_SECONDS, RateLimitedError, RateLimiter, RateRule, rate_limit_key
from services.audit.contracts import AuditLog, NewAuditEvent
from services.workflows.claims import may_have_acted
from services.workflows.contracts import (
    CronSchedules,
    DraftConflictError,
    InvalidGraphError,
    InvalidWorkflowError,
    NotPublishedError,
    TokenUse,
    TriggerTarget,
    WorkflowId,
    WorkflowLimits,
    WorkflowOffError,
    WorkflowsError,
    WorkflowStore,
)
from services.workflows.replies import WebhookCall
from services.workflows.reports import Report
from services.workflows.run_contracts import (
    CHAT_RESTARTED,
    NO_CALLER,
    SILENT,
    TERMINAL,
    AgentResult,
    AgentStart,
    AlreadyQueuedError,
    Attempt,
    ChatAnswering,
    ChatStart,
    ClientRun,
    ClientStart,
    ConversationWriter,
    InvalidInputsError,
    NewRun,
    NodeFailedError,
    NodeResult,
    NodeRun,
    NodeState,
    NodeWaitingError,
    Pin,
    PinOwner,
    PublicForm,
    Reply,
    Resolution,
    RunFilter,
    RunLock,
    RunNotFoundError,
    RunQueue,
    RunRecord,
    RunSummary,
    StartRequest,
    TooManyRunsError,
    UnknownAction,
    WebhookBodyError,
    WebhookNotFoundError,
    WorkflowRunId,
    WorkflowRunStore,
)
from services.workflows.steps import Step, StepTools, item_output, item_scope, items_of, main_output, run_step
from services.workflows.testing import (
    DraftTest,
    Plan,
    Planner,
    Source,
    TestProblemError,
    digest,
    fixture,
    selected,
    signature,
    signatures,
)

UNKNOWN_OUTCOME = NodeFailedError(
    "tool_outcome_unknown",
    "The worker stopped during this step, so its action may or may not have happened. It was not repeated.",
)
DELIVERY_UNKNOWN = NodeFailedError(
    "delivery_outcome_unknown",
    "The worker stopped while sending, so the message may or may not have arrived. It was not sent again; check the "
    "chat.",
)
OWN_RECOVERY = frozenset(
    {
        NodeType.FOR_EACH,
        NodeType.AGENT,
        NodeType.ASK,
        NodeType.EXECUTE_WORKFLOW,
        NodeType.RSS_FEED_READ,
        NodeType.REMOVE_DUPLICATES,
    }
)
"""Writing steps that may run again after a dead worker: they find their own earlier work by a fixed id or claim."""
INNER_STEPS = frozenset({NodeType.FOR_EACH, NodeType.LOOP})
"""Nodes whose settings hold variables only their own step can fill (`{{item}}`, `{{round}}`, `{{result}}`)."""
MAX_LISTED = 100
NOTIFY_AGAIN_AFTER = timedelta(minutes=1)
"""Gives the worker that ended a failed run time to start its handlers itself."""
MISSED_AFTER = timedelta(minutes=2)
"""A due time further back than this was missed (the server was down), not just reached."""


@dataclass(frozen=True, slots=True)
class Inside:
    """One pass through the steps of a container: an item of a For-each, or a round of a Loop."""

    container: str
    number: int
    """The item's index, or the round."""
    names: Mapping[str, Any]
    """What the steps may use besides earlier steps: `item` and `index`, or `round`."""

    @property
    def prefix(self) -> str:
        """Before a step's key where its results are stored. Node keys have no colon, so it never clashes."""
        return f"{self.container}:{self.number}:"


class RunInterruptedError(Exception):
    """The run was stopped, ended, or ran out of time while a container was working."""

    def __init__(self, error: NodeFailedError) -> None:
        super().__init__(error.code)
        self.error = error


@dataclass(frozen=True, slots=True)
class WorkflowRunService:
    workflows: WorkflowStore
    runs: WorkflowRunStore
    queue: RunQueue
    lock: RunLock
    steps: StepTools
    graph_limits: WorkflowLimits
    audit: AuditLog
    clock: Callable[[], datetime]
    schedules: CronSchedules
    limiter: RateLimiter
    sleep: Callable[[float], None] = time.sleep
    chats: Callable[[UUID], None] | None = None
    """Told that a run an agent started has ended, for a chat that may wait for it (spec W10-03)."""
    posts: ConversationWriter | None = None
    """Adds what a background run reports to the conversation it was started from (spec W10-03b)."""
    answers: ChatAnswering | None = None
    """Answers the chat message that started a run (spec W10-10)."""

    # ---------- the Admin UI ----------

    def preview_filter(
        self, caller: AdminCaller, settings: FilterSettings, sample: dict[str, Any], linked: bool
    ) -> dict[str, Any]:
        """Check caller-supplied data only. Never create a run or invoke upstream steps."""
        limits = self.steps.limits
        context = CollectionContext(str(caller.workspace_id), limits.max_body_bytes)
        try:
            context.check(sample)
            return filter_rows(settings, {settings.source.node_key: sample}, context, linked)
        except CollectionError as error:
            return {"error": error.code, "message": str(error)}

    def _owner(self, caller: AdminCaller, workflow_id: WorkflowId) -> PinOwner:
        return PinOwner(caller.workspace_id, workflow_id, caller.account_id)

    def pins(self, caller: AdminCaller, workflow_id: WorkflowId) -> list[Pin]:
        self.workflows.get(caller.workspace_id, workflow_id)
        cutoff = self.clock() - timedelta(days=self.steps.limits.retention_days())
        return [p for p in self.runs.pins(self._owner(caller, workflow_id)) if p.updated_at >= cutoff]

    def pin(self, caller: AdminCaller, workflow_id: WorkflowId, pin: Pin) -> None:
        record = self.workflows.get(caller.workspace_id, workflow_id)
        graph = parse(record.draft, self.graph_limits.max_nodes(caller.workspace_id))
        node = graph.by_key.get(pin.key)
        if node is None or node.parent:
            raise TestProblemError("pin_schema_mismatch")
        stamp = signature(graph, node)
        if pin.source_run_id:
            self._verify_snapshot(caller, workflow_id, pin, stamp)
        clean = fixture(node, pin.handle, pin.outputs, self.steps.limits)
        self.runs.put_pin(
            self._owner(caller, workflow_id), replace(pin, signature=stamp, outputs=clean, updated_at=self.clock())
        )

    def _verify_snapshot(self, caller: AdminCaller, workflow_id: WorkflowId, pin: Pin, stamp: str) -> None:
        if pin.source_run_id is None:
            raise TestProblemError("test_input_required")
        run, results = self.get(caller, WorkflowRunId(pin.source_run_id))
        previous = parse(run.graph, len(run.graph["nodes"]))
        original = previous.by_key.get(pin.key)
        if run.summary.workflow_id != workflow_id or not original or signature(previous, original) != stamp:
            raise TestProblemError("pin_schema_mismatch")
        result = next((r for r in results if r.key == pin.key and r.status == NodeRunStatus.SUCCEEDED), None)
        if not result:
            raise TestProblemError("test_input_required")
        output = (
            result.ports.get(pin.handle) if result.ports else result.outputs if result.handle == pin.handle else None
        )
        if output is None or digest(output) != digest(pin.outputs):
            raise TestProblemError("pin_schema_mismatch")

    def unpin(self, caller: AdminCaller, workflow_id: WorkflowId, key: str, handle: str) -> None:
        self.workflows.get(caller.workspace_id, workflow_id)
        self.runs.delete_pin(self._owner(caller, workflow_id), key, handle)

    def unresolved(self, caller: AdminCaller, workflow_id: WorkflowId) -> list[UnknownAction]:
        self.workflows.get(caller.workspace_id, workflow_id)
        return self.runs.unresolved(caller.workspace_id, workflow_id)

    def reconcile(self, caller: AdminCaller, run_id: WorkflowRunId, key: str, decision: tuple[Resolution, str]) -> None:
        self.runs.get(caller.workspace_id, run_id)
        record = {
            "actor": str(caller.account_id),
            "decision": decision[0].value,
            "reason": decision[1],
            "at": self.clock().isoformat(),
        }
        if not self.runs.reconcile(caller.workspace_id, run_id, key, record):
            raise TestProblemError("request_conflict")

    def attempts(self, caller: AdminCaller, run_id: WorkflowRunId) -> list[Attempt]:
        self.runs.get(caller.workspace_id, run_id)
        return self.runs.attempts(caller.workspace_id, run_id)

    def prepare(self, caller: AdminCaller, workflow_id: WorkflowId, request: DraftTest) -> tuple[Plan, NewRun]:
        record = self.workflows.get(caller.workspace_id, workflow_id)
        if record.draft_updated_at != request.expected_draft_updated_at:
            if request.plan_id:
                raise TestProblemError("test_plan_stale")
            raise DraftConflictError
        try:
            graph = parse(record.draft, self.graph_limits.max_nodes(caller.workspace_id))
        except GraphShapeError as error:
            raise InvalidGraphError(error.reason) from error
        planner = Planner(graph, self.steps.limits, self.clock(), workflow_id, caller.account_id)
        owner = self._owner(caller, workflow_id)
        results = self.runs.latest_results(owner, self.steps.limits.reuse_runs)
        plan, execution = planner.plan(request, self.runs.pins(owner), results)
        start = (
            self._start_outputs(
                graph, StartRequest(request.inputs, request.body, True, request.message), RunTrigger.TEST
            )
            if _start_of(graph).key in plan.keys(Source.EXECUTE)
            else {}
        )
        return plan, NewRun(workflow_id, None, RunTrigger.TEST, record.draft, start, caller.account_id, execution)

    def test_run(self, caller: AdminCaller, workflow_id: WorkflowId, request: DraftTest) -> WorkflowRunId:
        reserved = (
            WorkflowRunId(uuid5(workflow_id, f"{caller.workspace_id}/{caller.account_id}/{request.request_id}"))
            if request.request_id
            else None
        )
        fingerprint = digest(request.model_dump(mode="json"))
        if reserved and (previous := self.runs.load(reserved)):
            if previous.execution.get("fingerprint") != fingerprint:
                raise TestProblemError("request_conflict")
            return reserved
        try:
            plan, new = self.prepare(caller, workflow_id, request)
        except TestProblemError as exc:
            if request.plan_id and exc.message in {
                "test_input_required",
                "pin_schema_mismatch",
                "test_data_expired",
            }:
                raise TestProblemError("test_plan_stale") from exc
            raise
        if plan.plan_id != request.plan_id:
            raise TestProblemError("test_plan_stale")
        writes = plan.writes()
        if writes and any(item.key.split(":")[0] in writes for item in self.unresolved(caller, workflow_id)):
            raise TestProblemError("outcome_unknown")
        if plan.needs_confirmation and not request.confirm_actions:
            raise TestProblemError("confirmation_required")
        try:
            return self._queue(
                caller, replace(new, reserved_id=reserved, execution={**new.execution, "fingerprint": fingerprint})
            )
        except AlreadyQueuedError:
            if (
                reserved
                and (previous := self.runs.load(reserved))
                and previous.execution.get("fingerprint") == fingerprint
            ):
                return reserved
            raise TestProblemError("request_conflict") from None

    def start(self, caller: AdminCaller, workflow_id: WorkflowId, request: StartRequest) -> WorkflowRunId:
        """Queue a run of the published version, or of the draft for a test. Raises `NotPublishedError`,
        `InvalidWorkflowError` (a draft with problems), `InvalidInputsError`, or `TooManyRunsError`."""
        record = self.workflows.get(caller.workspace_id, workflow_id)
        version = record.summary.published_version
        if request.test:
            raw, version = record.draft, None
        elif version is None:
            raise NotPublishedError
        else:
            raw = self.workflows.version(caller.workspace_id, workflow_id, version).graph
        try:
            graph = parse(raw, self.graph_limits.max_nodes(caller.workspace_id))
        except GraphShapeError as error:
            raise InvalidGraphError(error.reason) from error
        problems = publish_problems(graph)
        if problems:
            raise InvalidWorkflowError(problems)
        if request.test and any(effect_of(node) is Effect.WRITE for node in graph.nodes):
            raise TestProblemError("confirmation_required")
        trigger = RunTrigger.TEST if request.test else RunTrigger.MANUAL
        start = self._start_outputs(graph, request, trigger)
        execution = {"signatures": signatures(graph, graph.by_key, frozenset())} if request.test else {}
        return self._queue(caller, NewRun(workflow_id, version, trigger, raw, start, caller.account_id, execution))

    def _queue(self, caller: AdminCaller, new: NewRun) -> WorkflowRunId:
        workflow_id, version, trigger = new.workflow_id, new.version, new.trigger
        if self.runs.count_queued(caller.workspace_id, workflow_id) >= self.steps.limits.max_queued:
            raise TooManyRunsError
        run_id = self.runs.create(caller.workspace_id, new)
        self.audit.record(
            NewAuditEvent(
                workspace_id=caller.workspace_id,
                actor=AuditActor.ACCOUNT,
                actor_id=str(caller.account_id),
                action=AuditAction.WORKFLOW_RUN_STARTED,
                run_id=run_id,
                details={"workflow_id": str(workflow_id), "trigger": trigger.value, "version": version},
            )
        )
        self.queue.enqueue(run_id)
        return run_id

    def _start_outputs(self, graph: Graph, request: StartRequest, trigger: RunTrigger) -> dict[str, Any]:
        return {
            "inputs": _checked_inputs(graph, request.inputs),
            "body": dict(request.body or {}),
            "time": self.clock().isoformat(),
            "trigger": trigger.value,
            "caller": dict(NO_CALLER),
            "message": dict(NO_MESSAGE) if request.message is None else message_of(request.message, channel="test"),
        }

    def recent(
        self, caller: AdminCaller, workflow_id: WorkflowId, wanted: RunFilter, limit: int = 50
    ) -> list[RunSummary]:
        self.workflows.get(caller.workspace_id, workflow_id)
        return self.runs.recent(caller.workspace_id, workflow_id, wanted, max(1, min(limit, MAX_LISTED)))

    def get(self, caller: AdminCaller, run_id: WorkflowRunId) -> tuple[RunRecord, list[NodeRun]]:
        run = self.runs.get(caller.workspace_id, run_id)
        return run, self.runs.node_runs(run_id)

    def state(self, caller: AdminCaller, run_id: WorkflowRunId) -> tuple[RunSummary, list[NodeState]]:
        """How far a run is, without the data of its nodes. Raises `RunNotFoundError`."""
        return self.runs.get(caller.workspace_id, run_id).summary, self.runs.node_states(run_id)

    def node(self, caller: AdminCaller, run_id: WorkflowRunId, key: str) -> NodeRun:
        """One node with its data. Raises `RunNotFoundError`, also for a node the run has not reached."""
        self.runs.get(caller.workspace_id, run_id)
        found = self.runs.node_run(run_id, key)
        if found is None:
            raise RunNotFoundError
        return found

    def stop(self, caller: AdminCaller, run_id: WorkflowRunId) -> None:
        """Raises `RunNotFoundError`. Sub-workflow runs it waits on stop too: they only run for it."""
        self._stop(caller.workspace_id, run_id)

    def _stop(self, workspace_id: WorkspaceId, run_id: WorkflowRunId) -> None:
        self.runs.request_stop(workspace_id, run_id)
        run = self.runs.load(run_id)
        if run and run.summary.status in TERMINAL:
            self._after_end(run)

    # ---------- schedules and webhooks (spec P4-05, item 4) ----------

    def webhook(self, token: str, raw: bytes) -> WebhookCall:
        """A POST to `/hooks/workflows/{token}`. Raises `WebhookNotFoundError`, `WebhookBodyError`,
        `RateLimitedError`, or `TooManyRunsError`."""
        target, graph = self._addressed("webhook", token)
        if len(raw) > self.steps.limits.max_body_bytes:
            raise WebhookBodyError
        try:
            body = json.loads(raw or b"{}")
        except ValueError as error:
            raise WebhookBodyError from error
        if not isinstance(body, dict):
            raise WebhookBodyError
        self._count_call(target)
        wait_seconds = response_seconds(_start_of(graph).settings)
        execution = {"awaited": True} if wait_seconds else {}
        run_id = self._start_system(target, graph, RunTrigger.WEBHOOK, body=body, execution=execution)
        return WebhookCall(run_id, wait_seconds)

    def webhook_reply(self, run_id: WorkflowRunId) -> Reply | None:
        """What the caller waiting for this run gets: the answer a step gave, else how the run ended. None while
        there is neither. A failure's reason is for the admin only."""
        if reply := self.runs.replied(run_id):
            return reply
        run = self.runs.load(run_id)
        if run and run.summary.status not in TERMINAL:
            return None
        if run and run.summary.status is WorkflowRunStatus.SUCCEEDED:
            # An answer may have been stored between the two reads.
            return self.runs.replied(run_id) or Reply(200, {}, "json", dict(run.outputs))
        failed = {"code": "workflow_failed", "message": "The workflow failed."}
        return self.runs.replied(run_id) or Reply(500, {}, "json", failed)

    def form(self, token: str) -> PublicForm:
        """What the page of a form shows. Raises `WebhookNotFoundError`."""
        target, graph = self._addressed("form", token)
        settings = _start_of(graph).settings
        shown = settings["form"]
        return PublicForm(shown.get("title") or target.name, shown.get("description", ""), settings["inputs"])

    def submit_form(self, token: str, values: Mapping[str, Any], submission_id: UUID) -> WorkflowRunId:
        """Start a run with a form's answers. The same submission again is the run it started. Raises
        `WebhookNotFoundError`, `InvalidInputsError`, `RateLimitedError`, or `TooManyRunsError`."""
        target, graph = self._addressed("form", token)
        reserved = WorkflowRunId(uuid5(target.workflow_id, f"form/{submission_id}"))
        if self.runs.load(reserved):
            return reserved
        self._count_call(target)
        inputs = _checked_inputs(graph, values)
        try:
            return self._start_system(target, graph, RunTrigger.FORM, inputs=inputs, reserved_id=reserved)
        except AlreadyQueuedError:
            return reserved

    def _addressed(self, use: TokenUse, token: str) -> tuple[TriggerTarget, Graph]:
        """The workflow behind a public address, when it is on and its published Start step uses that address."""
        target = self.workflows.by_token(use, token)
        if target is None or not target.enabled or target.published_version is None:
            raise WebhookNotFoundError
        graph = self._published(target)
        if _start_of(graph).settings.get(use) in (None, False):
            raise WebhookNotFoundError
        return target, graph

    def _count_call(self, target: TriggerTarget) -> None:
        """Webhook calls and forms share one limit per workflow. Raises `RateLimitedError`."""
        key = rate_limit_key(target.workspace_id, "workflow-hook", target.workflow_id)
        decision = self.limiter.hit(
            [RateRule(key, self.steps.limits.webhook_calls_per_minute, RATE_LIMIT_WINDOW_SECONDS)]
        )
        if not decision.allowed:
            raise RateLimitedError(decision.retry_after_seconds)

    def fire_schedules(self, limit: int = 100) -> int:
        """Called every minute by `beat`: start the workflows whose schedule is due, and set their next time."""
        now = self.clock()
        for waiting in self.runs.due(now, limit):
            self.queue.enqueue(waiting)
        for lost in self.runs.requeue(now - timedelta(seconds=self.steps.limits.requeue_after_seconds), limit):
            self.queue.enqueue(lost)
        for parent in self.runs.overdue_parents(limit):
            self.queue.enqueue(parent)
        for failed in self.runs.unnotified(now - NOTIFY_AGAIN_AFTER, limit):
            if run := self.runs.load(failed):
                self._notify_failure(run)
        for silent in self.runs.unreported(now - NOTIFY_AGAIN_AFTER, limit):
            self._report(silent)
        return sum(self._fire(target, now) for target in self.workflows.due(now, limit))

    def _fire(self, target: TriggerTarget, now: datetime) -> bool:
        """Move a due schedule on and start its run. False when nothing started."""
        try:
            graph = self._published(target)
        except (InvalidGraphError, InvalidWorkflowError):
            self.workflows.move_next_run(target.workflow_id, target.next_run_at or now, None)
            return False
        schedule = _start_of(graph).settings.get("schedule") or {}
        if not schedule.get("cron") or target.next_run_at is None:
            self.workflows.move_next_run(target.workflow_id, target.next_run_at or now, None)
            return False
        following = self.schedules.next_after(schedule["cron"], schedule.get("timezone", "UTC"), now)
        if not self.workflows.move_next_run(target.workflow_id, target.next_run_at, following):
            return False  # another worker fired it
        missed = now - target.next_run_at > MISSED_AFTER
        if missed and schedule.get("missed", "once") == "skip":
            reason = "schedule_missed"
        elif schedule.get("skip_if_running", True) and self.runs.has_open(target.workflow_id):
            reason = "still_running"
        else:
            try:
                self._start_system(target, graph, RunTrigger.SCHEDULE)
                return True
            except TooManyRunsError:
                reason = "too_many_runs"
        self._skip_schedule(target, graph, reason)
        return False

    def _skip_schedule(self, target: TriggerTarget, graph: Graph, reason: str) -> None:
        """Leave a line in the history, so that a schedule that starts nothing does not look broken."""
        start = {"inputs": {}, "body": {}, "time": self.clock().isoformat(), "trigger": RunTrigger.SCHEDULE.value}
        start |= {"caller": dict(NO_CALLER), "message": dict(NO_MESSAGE)}
        version = target.published_version
        self.runs.create(
            target.workspace_id,
            NewRun(target.workflow_id, version, RunTrigger.SCHEDULE, dump(graph), start, None, skipped=reason),
        )

    def forget_old_runs(self) -> int:
        cutoff = self.clock() - timedelta(days=self.steps.limits.retention_days())
        return self.runs.forget_before(cutoff)

    def start_for_agent(self, start: AgentStart) -> WorkflowRunId:
        """Queue the published version for a tool call. The same `reserved_id` again is the run it started.

        Raises `WorkflowOffError`, `InvalidInputsError`, `TooManyRunsError`, or another `WorkflowsError`."""
        execution: dict[str, Any] = {"ancestors": list(start.chain), "origin": dict(start.origin)}
        if conversation := start.origin.get("conversation_id"):
            execution["chat"] = conversation
        return self._start_called(start, RunTrigger.AGENT, execution, start.report)

    def start_for_client(self, start: ClientStart) -> WorkflowRunId:
        """The same for a server with an API key, who may be waiting for the end. Raises as `start_for_agent`."""
        return self._start_called(start, start.trigger, {"client": dict(start.client), "awaited": True})

    def start_for_event(
        self, workspace_id: WorkspaceId, workflow_id: WorkflowId, version: int, body: Mapping[str, Any]
    ) -> WorkflowRunId:
        """Queue a run for an event of the stream that `version` listens to; the limits of webhook calls hold.

        Raises `WorkflowOffError` also when another version is published by now, `RateLimitedError`, or
        `TooManyRunsError`."""
        target, graph = self._callable(workspace_id, workflow_id)
        if target.published_version != version:
            raise WorkflowOffError
        self._count_call(target)
        return self._start_system(target, graph, RunTrigger.SSE, body=body)

    def chat_trigger(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> ChatTrigger | None:
        """How chat messages start the published workflow; None when it is off or they do not."""
        try:
            return chat_trigger(self._callable(workspace_id, workflow_id)[1])
        except WorkflowsError:
            return None

    def start_for_chat(self, start: ChatStart) -> WorkflowRunId:
        """The same for a message to the workflow's bot. Raises as `start_for_agent`."""
        execution = {"chat": str(start.report.conversation_id)}
        return self._start_called(start, RunTrigger.CHAT, execution, start.report)

    def _callable(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> tuple[TriggerTarget, Graph]:
        summary = self.workflows.get(workspace_id, workflow_id).summary
        if not summary.enabled or summary.published_version is None:
            raise WorkflowOffError
        target = TriggerTarget(workspace_id, workflow_id, True, summary.published_version, None)
        return target, self._published(target)

    def _start_called(
        self,
        start: AgentStart | ClientStart | ChatStart,
        trigger: RunTrigger,
        execution: Mapping[str, Any],
        report: Report | None = None,
    ) -> WorkflowRunId:
        reserved = start.reserved_id
        if reserved is not None and self.runs.load(reserved) is not None:
            return reserved
        target, graph = self._callable(start.workspace_id, start.workflow_id)
        if isinstance(start, ChatStart):
            given = {"message": start.message}
        else:
            given = {"inputs": _checked_inputs(graph, start.inputs)}
        try:
            return self._start_system(
                target,
                graph,
                trigger,
                reserved_id=reserved,
                caller=start.caller,
                execution=execution,
                report=report,
                **given,
            )
        except AlreadyQueuedError:
            if reserved is None:
                raise
            return reserved

    def client_run(self, workspace_id: WorkspaceId, run_id: WorkflowRunId) -> ClientRun | None:
        """A run with whose it is; the caller of this decides who may see it."""
        run, found = self.runs.load(run_id), self.result_for_agent(workspace_id, run_id)
        if run is None or found is None:
            return None
        return ClientRun(found.status, found.outputs, found.message, run.execution.get("client", {}))

    def result_for_agent(self, workspace_id: WorkspaceId, run_id: WorkflowRunId) -> AgentResult | None:
        run = self.runs.load(run_id)
        if run is None or run.workspace_id != workspace_id:
            return None
        status = run.summary.status
        message = self._stop_message(run) if status is WorkflowRunStatus.FAILED else None
        return AgentResult(status, run.outputs if status is WorkflowRunStatus.SUCCEEDED else {}, message)

    def report_for_agent(self, workspace_id: WorkspaceId, run_id: WorkflowRunId, report: Report) -> bool:
        """The chat stopped waiting: have the run report when it ends. False when it already ended."""
        run = self.runs.load(run_id)
        return run is not None and run.workspace_id == workspace_id and self.runs.request_report(run_id, report)

    def _stop_message(self, run: RunRecord) -> str | None:
        stops = {n["key"] for n in run.graph.get("nodes", []) if n.get("type") == NodeType.STOP_ERROR}
        failed = (n.key for n in self.runs.node_states(run.summary.id) if n.status is NodeRunStatus.FAILED)
        ended_by = next((key for key in failed if key.rpartition(":")[2] in stops), None)
        found = self.runs.node_run(run.summary.id, ended_by) if ended_by else None
        return found.error_message if found else None

    def stop_for_agent(self, workspace_id: WorkspaceId, run_id: UUID) -> None:
        """Stop a run together with the chat that waits for it. Does nothing when it is gone."""
        try:
            self._stop(workspace_id, WorkflowRunId(run_id))
        except RunNotFoundError:
            return

    def _published(self, target: TriggerTarget) -> Graph:
        raw = self.workflows.version(target.workspace_id, target.workflow_id, target.published_version or 0).graph
        try:
            graph = parse(raw, len(raw.get("nodes", [])) or 1)
        except GraphShapeError as error:
            raise InvalidGraphError(error.reason) from error
        if problems := publish_problems(graph):
            raise InvalidWorkflowError(problems)
        return graph

    def _start_system(
        self,
        target: TriggerTarget,
        graph: Graph,
        trigger: RunTrigger,
        reserved_id: WorkflowRunId | None = None,
        report: Report | None = None,
        **given: Mapping[str, Any],
    ) -> WorkflowRunId:
        """`given` is what the run starts with: a call's `body`, a form's `inputs`, an agent's `caller`, a chat
        `message`; and the run's `execution`."""
        if self.runs.count_queued(target.workspace_id, target.workflow_id) >= self.steps.limits.max_queued:
            raise TooManyRunsError
        start = {
            "inputs": dict(given.get("inputs", {})),
            "body": dict(given.get("body", {})),
            "time": self.clock().isoformat(),
            "trigger": trigger.value,
            "caller": dict(given.get("caller", NO_CALLER)),
            "message": dict(given.get("message", NO_MESSAGE)),
        }
        new = NewRun(
            target.workflow_id,
            target.published_version,
            trigger,
            dump(graph),
            start,
            None,
            dict(given.get("execution", {})),
            reserved_id=reserved_id,
            report=report,
        )
        run_id = self.runs.create(target.workspace_id, new)
        self.audit.record(
            NewAuditEvent(
                workspace_id=target.workspace_id,
                actor=AuditActor.SYSTEM,
                action=AuditAction.WORKFLOW_RUN_STARTED,
                run_id=run_id,
                details={"workflow_id": str(target.workflow_id), "trigger": trigger.value},
            )
        )
        self.queue.enqueue(run_id)
        return run_id

    def _notify_failure(self, run: RunRecord) -> None:
        """Only a final production failure triggers handlers, never a recovery branch or an error handler's child.

        The run stays `notify_pending` when a worker dies here or a handler's queue is full; the minute tick then
        calls this again. Fixed run ids keep a handler from hearing twice."""
        summary = run.summary
        if summary.status is not WorkflowRunStatus.FAILED or summary.trigger in SILENT:
            return
        told = True
        failed = next(
            (n.key for n in self._nodes(run).values() if n.status is NodeRunStatus.FAILED and n.handle is None),
            None,
        )
        body = {
            "workflow_id": str(summary.workflow_id),
            "run_id": str(summary.id),
            "node": failed,
            "code": summary.error_code,
            "link": f"/workflows/{summary.workflow_id}/runs?run={summary.id}",
        }
        for target in self.workflows.error_handlers(run.workspace_id, summary.workflow_id):
            if target.workflow_id == summary.workflow_id:
                continue
            reserved = WorkflowRunId(uuid5(summary.id, f"error:{target.workflow_id}"))
            try:
                graph = self._published(target)
                self._start_system(target, graph, RunTrigger.ERROR, body=body, reserved_id=reserved)
            except TooManyRunsError:
                told = False
            except (AlreadyQueuedError, WorkflowsError):
                continue
        if told:
            self.runs.mark_notified(summary.id)

    # ---------- the worker ----------

    def advance(self, run_id: WorkflowRunId) -> bool:
        """Move the run as far as it goes. False when another worker holds it, so the task should try again."""
        with self.lock.hold(run_id) as held:
            if not held:
                return False
            run = self.runs.load(run_id)
            if run is None:
                return True
            if run.summary.status in TERMINAL:
                self._after_end(run)  # the worker that ended it may have died before telling anyone
                return True
            if run.stop_requested:
                self._finish(run, WorkflowRunStatus.STOPPED, {})
            elif self.runs.mark_running(run_id):
                self._drive(run)
            after = self.runs.load(run_id)
            if after and after.stop_requested and after.summary.status is WorkflowRunStatus.WAITING:
                # Asked to stop after the last look, just before it began to wait.
                self.runs.request_stop(after.workspace_id, run_id)
                after = self.runs.load(run_id)
            if after and after.summary.status in TERMINAL:
                self._notify_failure(after)
                self._after_end(after)
            return True

    def _after_end(self, run: RunRecord) -> None:
        """Every way a run ends comes here: its parent or the chat goes on, and the runs it still waited on
        stop. Safe to repeat. The minute tick (`overdue_parents`) covers a worker that died before this."""
        if run.summary.status is WorkflowRunStatus.STOPPED:
            # A run stopped while it waited never went through `_finish`.
            release = self._did_nothing(run, run.summary.status)
            self.runs.settle_claims(run.summary.id, run.summary.status, release=release)
        if run.execution.get("parent_id"):
            self.continue_after(run.summary.id)
        if run.execution.get("awaited") and self.steps.woken:
            self.steps.woken(run.summary.id)
        if self.chats is not None and run.execution.get("origin"):
            self.chats(run.summary.id)
        self._report(run.summary.id)
        self._stop_agents(run)
        for child_id in self.runs.open_children(run.summary.id):
            self.runs.request_stop(run.workspace_id, child_id)
            child = self.runs.load(child_id)
            if child and child.summary.status in TERMINAL:
                self._after_end(child)

    def _stop_agents(self, run: RunRecord) -> None:
        """The agents its steps waited for work for nobody now."""
        if self.steps.agents is None:
            return
        agents = {n["key"] for n in run.graph.get("nodes", []) if _runs_agent(n)}
        for key, chat_run_id in self.runs.waited_on(run.summary.id).items():
            if key.rpartition(":")[2] in agents:
                self.steps.agents.stop(chat_run_id)

    def _report(self, run_id: WorkflowRunId) -> None:
        """Tell the conversation how a run ended. The run's id is the message's, so repeating adds nothing."""
        run = self.runs.load(run_id)
        if self.posts is None or run is None or run.report is None or run.summary.status not in TERMINAL:
            return
        succeeded = run.summary.status is WorkflowRunStatus.SUCCEEDED
        left = run.summary.error_code == CHAT_RESTARTED  # the person started over: nothing more is said about it
        if run.report.chat_run_id is not None:
            if self.answers is None:
                return
            text = (
                ""
                if left
                else run.report.answer(succeeded=succeeded, outputs={} if self._replied(run) else run.outputs)
            )
            if run.report.asked and text:
                self.posts.post(run.workspace_id, run.report.conversation_id, run_id, text)
            self.answers.finish(run.report.chat_run_id, "" if run.report.asked else text, succeeded=succeeded)
            self.runs.mark_reported(run_id)
            return
        if not left:
            text = run.report.written(succeeded=succeeded, outputs=run.outputs)
            self.posts.post(run.workspace_id, run.report.conversation_id, run_id, text)
        self.runs.mark_reported(run_id)

    def answer_with(self, question_run: WorkflowRunId, chat_run_id: UUID) -> bool:
        """Let the message that answered a question carry what the workflow says next (spec W10-12). False when the
        message that started the run still does. Safe to repeat."""
        if self.runs.run_for_chat(chat_run_id):
            return True
        found = self.runs.answering(question_run)
        if found is None or not found[1].asked:
            return False
        self.runs.set_report(found[0], replace(found[1], chat_run_id=chat_run_id, asked=False))
        return True

    def stop_for_chat(self, chat_run_id: UUID) -> bool:
        """Stop the run that answers a message. False when there is none."""
        found = self.runs.run_for_chat(chat_run_id)
        if found is not None:
            self._stop(*found)
        return found is not None

    def _replied(self, run: RunRecord) -> bool:
        """Whether a Reply step of the run already answered. One that asked did not."""
        replies = {
            n["key"]
            for n in run.graph.get("nodes", [])
            if n.get("type") == NodeType.REPLY and not n.get("settings", {}).get("wait")
        }
        return any(
            n.status is NodeRunStatus.SUCCEEDED and n.key.rpartition(":")[2] in replies
            for n in self.runs.node_states(run.summary.id)
        )

    def continue_after(self, waiting_on: UUID) -> None:
        """An agent run or a request a node waits on has ended: queue its run again."""
        run_id = self.runs.run_waiting_on(waiting_on)
        if run_id is not None:
            self.queue.enqueue(run_id)

    def fail_unexpectedly(self, run_id: WorkflowRunId) -> None:
        """Called by the task when `advance` raised: end the run as failed. No-op once it ended."""
        if run := self.runs.load(run_id):
            self._finish(run, WorkflowRunStatus.FAILED, {}, NodeFailedError("internal_error", "The run failed."))
        if after := self.runs.load(run_id):
            self._notify_failure(after)
            self._after_end(after)

    def _finish(
        self,
        run: RunRecord,
        status: WorkflowRunStatus,
        outputs: Mapping[str, Any],
        error: NodeFailedError | None = None,
    ) -> None:
        self.runs.finish(run.summary.id, status, outputs, error, release=self._did_nothing(run, status))

    def _did_nothing(self, run: RunRecord, status: WorkflowRunStatus) -> bool:
        """Whether a run that did not succeed surely left nothing behind, so the items it claimed may come again."""
        if status is WorkflowRunStatus.SUCCEEDED:
            return False
        try:
            graph = parse(run.graph, len(run.graph.get("nodes", [])) or 1)
        except GraphShapeError:
            return False
        run_id = run.summary.id
        return not may_have_acted(graph, self.runs.node_states(run_id), partial(self.runs.node_run, run_id))

    def _drive(self, run: RunRecord) -> None:
        try:
            graph = parse(run.graph, len(run.graph.get("nodes", [])) or 1)
        except GraphShapeError as error:
            self._finish(run, WorkflowRunStatus.FAILED, {}, NodeFailedError(error.reason))
            return
        if "execute" not in run.execution and (problems := publish_problems(graph)):
            self._finish(run, WorkflowRunStatus.FAILED, {}, NodeFailedError(problems[0].code))
            return
        if skipped := run.execution.get("skipped"):
            reached = self._nodes(run)
            self.runs.skip_nodes(run, [key for key in skipped if key not in reached])
        self._advance(run, selected(graph, run.execution))

    def _advance(self, run: RunRecord, graph: Graph) -> None:
        while True:
            current = self.runs.load(run.summary.id)
            if current is None or current.summary.status in TERMINAL:
                return
            if current.stop_requested:
                self._finish(run, WorkflowRunStatus.STOPPED, _end_outputs(graph, self._nodes(run)))
                return
            error = self._timeout(current)
            if error is None and not self._recover(current, graph, self._nodes(run)):
                return
            nodes = self._nodes(run)
            # A step failed for good when a worker died between storing its failure and ending the run.
            if error := error or _broken(nodes):
                self._finish(run, WorkflowRunStatus.FAILED, {}, error)
                return
            following = next_nodes(outer(graph), _finished(graph, nodes), frozenset())
            if following.skipped:
                self.runs.skip_nodes(current, following.skipped)
            if not following.ready:
                self._finish(run, WorkflowRunStatus.SUCCEEDED, _end_outputs(graph, nodes))
                return
            if not self._run_node(current, graph.by_key[following.ready[0]], nodes, graph):
                return

    def _timeout(self, run: RunRecord) -> NodeFailedError | None:
        if run.summary.working_ms <= self.steps.limits.max_working_seconds * 1000:
            return None
        return NodeFailedError("run_timeout", "The run took longer than allowed.")

    def _nodes(self, run: RunRecord, inside: Inside | None = None) -> dict[str, NodeRun]:
        """The steps by node key: those of the run itself, or those of one pass through a container."""
        prefix = inside.prefix if inside else ""
        found = self.runs.node_runs(run.summary.id, prefix)
        return {node.key.removeprefix(prefix): replace(node, key=node.key.removeprefix(prefix)) for node in found}

    def _recover(
        self, run: RunRecord, graph: Graph, nodes: Mapping[str, NodeRun], inside: Inside | None = None
    ) -> bool:
        """A writing step left `running` by a dead worker fails rather than act again. Other steps run again."""
        for key, state in nodes.items():
            if state.status is not NodeRunStatus.RUNNING or key in run.execution.get("mocks", {}):
                continue
            node = graph.by_key[key]
            if error := _unknown_outcome(node, state):
                return self._fail(run, node, error, inside)
        return True

    def _run_node(
        self, run: RunRecord, node: Node, nodes: Mapping[str, NodeRun], graph: Graph, inside: Inside | None = None
    ) -> bool:
        """Run one node and store its result. False when the run now waits or ended because of it. Inside a
        container a failure without an error branch is raised instead: the container decides what it means."""
        key = _stored_key(node, inside)
        scope, ports = _bindings(run, node, nodes, graph)
        if inside:
            scope.update(inside.names)
            if not graph.incoming(node.key):
                ports["in"] = inside.names
        if ready := _without_running(run, node, ports):
            self.runs.begin_node(run, key, {})
            self.runs.finish_node(run.summary.id, key, ready)
            return True
        try:
            inputs = _inputs(node, scope)
        except VariableMissingError as error:
            self.runs.begin_node(run, key, {})
            missing = NodeFailedError("variable_missing", f"No value for {error.reference}.")
            return self._fail(run, node, missing, inside)
        earlier = nodes.get(node.key)
        retrying = earlier is not None and "resume_at" in earlier.outputs and "try" in earlier.outputs
        waiting = earlier is not None and earlier.status is NodeRunStatus.WAITING
        if earlier and retrying and waiting and datetime.fromisoformat(earlier.outputs["resume_at"]) > self.clock():
            self.runs.wait_node(run.summary.id, key, None, earlier.outputs)
            return False
        if waiting and not retrying:
            self.runs.rerun_node(run.summary.id, key)
        else:
            self.runs.begin_node(run, key, inputs)
        kept = {} if earlier is None or retrying else {k: v for k, v in earlier.outputs.items() if k != "try"}
        step = Step(
            run.workspace_id,
            run.summary.id,
            key,
            node.type,
            node.settings,
            scope,
            int(earlier.outputs.get("try", 1)) if earlier else 1,
            earlier=kept,
            workflow_id=run.summary.workflow_id,
            version=node.version,
            linked=_linked(graph, node),
            graph=graph,
            ports=ports,
            chat=UUID(chat) if (chat := run.execution.get("chat")) else None,
            is_test=run.summary.trigger is RunTrigger.TEST,
        )
        execute = partial(self._contain, run, node, step, nodes) if is_container(node) else None
        return self._try(run, node, step, execute or partial(self._execute, run, node, step, earlier), inside)

    def _try(
        self, run: RunRecord, node: Node, step: Step, execute: Callable[[], NodeResult], inside: Inside | None
    ) -> bool:
        """One attempt. False when the run now waits or ended."""
        started, number = time.monotonic(), step.attempt
        try:
            result = execute()
        except RunInterruptedError as interrupted:
            self.runs.fail_node(run.summary.id, step.key, interrupted.error, None)
            return True  # `_advance` sees why and ends the run
        except NodeWaitingError as waiting:
            self._worked(run, node, started)
            state = {**waiting.outputs, "try": number} if number > 1 else waiting.outputs
            self.runs.wait_node(run.summary.id, step.key, waiting.waiting_on, state)
            if waiting.then is not None:
                waiting.then()
            return False
        except NodeFailedError as error:
            self._worked(run, node, started)
            if can_retry(node) and error.retryable and number <= int(node.settings.get("retry", 0)):
                self._retry_later(run, step.key, error, number)
                return False
            return self._fail(run, node, error, inside)
        self._worked(run, node, started)
        self.runs.finish_node(run.summary.id, step.key, result)
        return True

    def _worked(self, run: RunRecord, node: Node, started: float) -> None:
        if is_container(node):
            return  # its steps counted their own time
        self.runs.add_working_ms(run.summary.id, int((time.monotonic() - started) * 1000))

    def _retry_later(self, run: RunRecord, key: str, error: NodeFailedError, number: int) -> None:
        """Store the failed attempt and let the run wait without a worker until the next one."""
        limits = self.steps.limits
        delay = min(limits.retry_seconds * 2 ** (number - 1), limits.retry_max_seconds)
        delay = max(delay + random.uniform(0, delay / 10), error.retry_after_seconds or 0)  # noqa: S311
        resume = self.clock() + timedelta(seconds=delay)
        self.runs.retry_node(run.summary.id, key, error, {"try": number + 1, "resume_at": resume.isoformat()})
        if delay and self.steps.later is not None:
            self.steps.later(run.summary.id, delay)
        else:
            self.queue.enqueue(run.summary.id)

    def _execute(self, run: RunRecord, node: Node, step: Step, earlier: NodeRun | None) -> NodeResult:
        if node.type is NodeType.FOR_EACH:
            return self._for_each(run, node, step.scope, earlier)
        if node.type is NodeType.LOOP:
            return self._loop(run, node, step.scope, earlier)
        if node.type is NodeType.EXECUTE_WORKFLOW:
            return self._child(run, step)
        return run_step(step, self.steps)

    # ---------- containers ----------

    def _contain(self, run: RunRecord, node: Node, step: Step, nodes: Mapping[str, NodeRun]) -> NodeResult:
        return self._items(run, node, step, nodes) if node.type is NodeType.FOR_EACH else self._rounds(run, step, nodes)

    def _pass(
        self, run: RunRecord, step: Step, nodes: Mapping[str, NodeRun], inside: Inside, state: Mapping[str, Any]
    ) -> tuple[NodeResult, dict[str, Any]]:
        """Run the container's steps once: the result of the last one, and what the container's settings may read.

        Each step is stored under its own key, so a worker taking over goes on after the last finished step. Raises
        `NodeWaitingError` with `state` when a step waits, and `NodeFailedError` when one failed for good."""
        graph = step.graph
        if graph is None:
            raise NodeFailedError("internal_error")
        inner = children(graph, step.node_key)
        while True:
            current = self._still_running(run)
            reached = self._nodes(run, inside)
            self._recover(current, inner, reached, inside)
            reached = self._nodes(run, inside)
            if broken := _broken(reached):
                raise broken
            following = next_nodes(inner, _finished(inner, reached), frozenset())
            if following.skipped:
                self.runs.skip_nodes(current, [inside.prefix + key for key in following.skipped])
            if not following.ready:
                break
            if not self._run_node(current, graph.by_key[following.ready[0]], {**nodes, **reached}, graph, inside):
                raise NodeWaitingError(uuid4(), dict(state))
        scope = {**_scope(run, reached), **step.scope, **inside.names}
        return _last_result(reached), scope

    def _still_running(self, run: RunRecord) -> RunRecord:
        current = self.runs.load(run.summary.id)
        if current is None or current.summary.status in TERMINAL or current.stop_requested:
            raise RunInterruptedError(NodeFailedError("run_stopped", "The run was stopped."))
        if timeout := self._timeout(current):
            raise RunInterruptedError(timeout)
        return current

    def _items(self, run: RunRecord, node: Node, step: Step, nodes: Mapping[str, NodeRun]) -> NodeResult:
        """Items one after another. `items` keeps each one's state, so the run goes on at the item it left."""
        settings, limit = node.settings, self.steps.limits.max_items
        items, done = _batches(settings, step.scope, limit), [dict(item) for item in step.earlier.get("items", [])]
        if done and done[-1]["status"] in {"running", "waiting"}:
            done.pop()
        for index in range(len(done), len(items)):
            done.append({"index": index, "status": "running"})
            self.runs.progress_node(run.summary.id, step.key, {"items": done})
            inside = Inside(node.key, index, {"item": items[index], "index": index})
            waiting = [*done[:-1], {"index": index, "status": "waiting"}]
            try:
                last, scope = self._pass(run, step, nodes, inside, {"items": waiting})
                output = resolve(settings["output"], scope) if settings.get("output") else main_output(last)
                done[-1] = {"index": index, "status": "succeeded", "output": output}
            except (NodeFailedError, VariableMissingError) as error:
                failed = error if isinstance(error, NodeFailedError) else _missing_value(error)
                done[-1] = {"index": index, "status": "failed", "error": failed.code}
                if settings.get("on_failure") != "skip":
                    self.runs.progress_node(run.summary.id, step.key, {"items": done})
                    raise failed from error
            self.runs.progress_node(run.summary.id, step.key, {"items": done})
        return _collected(done, flatten=bool(settings.get("flatten")))

    def _rounds(self, run: RunRecord, step: Step, nodes: Mapping[str, NodeRun]) -> NodeResult:
        """Rounds until `until` holds. Between rounds the run waits without a worker; `resume_at` lets the minute
        tick go on when the timer was lost."""
        settings, state = step.settings, dict(step.earlier)
        number, limit = int(state.get("round", 1)), int(settings.get("max_rounds", 10))
        pause = int(settings.get("wait_seconds", 30))
        if (due := state.get("resume_at")) and datetime.fromisoformat(due) > self.clock():
            raise NodeWaitingError(uuid4(), state)
        while True:
            self.runs.progress_node(run.summary.id, step.key, {"round": number})
            inside = Inside(step.node_key, number, {"round": number})
            last, scope = self._pass(run, step, nodes, inside, {"round": number})
            outputs = dict(last.outputs)
            try:
                met = _holds(settings.get("until", {}), {**scope, "result": outputs})
            except VariableMissingError as error:
                raise _missing_value(error) from error
            if met or number >= limit:
                if not met and settings.get("on_limit", "fail") != "continue":
                    raise NodeFailedError("loop_limit_reached", f"The condition was not met after {number} rounds.")
                reached = {} if met else {"limit_reached": True}
                return NodeResult({"result": outputs, "rounds": number, **reached}, OUT)
            number += 1
            if pause and self.steps.later is not None:
                kept = {"round": number, "resume_at": (self.clock() + timedelta(seconds=pause)).isoformat()}
                raise NodeWaitingError(uuid4(), kept, then=partial(self.steps.later, run.summary.id, pause))
            if pause:
                self.sleep(pause)

    def _child(self, run: RunRecord, step: Step) -> NodeResult:
        child_id = WorkflowRunId(uuid5(run.summary.id, step.key))
        child = self.runs.load(child_id)
        if child is None:
            child_id = self._spawn(run, step, child_id)
        elif child.workspace_id != run.workspace_id or child.execution.get("parent_id") != str(run.summary.id):
            raise NodeFailedError("child_conflict")
        elif child.summary.status in TERMINAL:
            if child.summary.status is WorkflowRunStatus.SUCCEEDED:
                return NodeResult({"run_id": str(child_id), "outputs": dict(child.outputs)}, "out")
            raise NodeFailedError("child_failed", child.error_message or "Child workflow did not succeed.")
        callback = (
            partial(self.queue.enqueue, child_id)
            if child is None or child.summary.status is WorkflowRunStatus.QUEUED
            else None
        )
        raise NodeWaitingError(child_id, {"run_id": str(child_id)}, then=callback)

    def _spawn(self, run: RunRecord, step: Step, child_id: WorkflowRunId) -> WorkflowRunId:
        workflow_id = WorkflowId(UUID(step.settings["workflow_id"]))
        version = step.settings["version"]
        chain = [*run.execution.get("ancestors", []), str(run.summary.workflow_id)]
        if str(workflow_id) in chain:
            raise NodeFailedError("recursive_workflow")
        if self.runs.count_queued(run.workspace_id, workflow_id) >= self.steps.limits.max_queued:
            raise NodeFailedError("queue_full")
        try:
            raw = self.workflows.version(run.workspace_id, workflow_id, version).graph
            graph = parse(raw, self.graph_limits.max_nodes(run.workspace_id))
            request = StartRequest(inputs=fill_all(step.settings.get("inputs", {}), step.scope))
            start = self._start_outputs(graph, request, run.summary.trigger)
            start |= {name: run.start[name] for name in ("caller", "message") if name in run.start}
        except (GraphShapeError, WorkflowsError, VariableMissingError) as exc:
            raise NodeFailedError("invalid_child_workflow") from exc
        execution = {"parent_id": str(run.summary.id), "ancestors": chain}
        if chat := run.execution.get("chat"):
            execution["chat"] = chat
        new = NewRun(
            workflow_id,
            version,
            run.summary.trigger,
            raw,
            start,
            run.summary.started_by,
            execution,
            reserved_id=child_id,
        )
        return self.runs.create(run.workspace_id, new)

    def _for_each(self, run: RunRecord, node: Node, scope: Mapping[str, Any], earlier: NodeRun | None) -> NodeResult:
        """Items one after another, each stored as it ends; a worker taking over continues after the last one, and
        an item that waits for an agent or a person makes the whole node wait."""
        items = _batches(node.settings, scope, self.steps.limits.max_items)
        inner = node.settings["step"]
        kind, skip = NodeType(inner["type"]), node.settings.get("on_failure") == "skip"
        done = [dict(item) for item in (earlier.outputs.get("items", []) if earlier else [])]
        first = self._first_open_item(run, node, done, kind, skip=skip)
        for index in range(first, len(items)):
            wait = done[index].get("wait", {}) if index < len(done) else {}
            item: dict[str, Any] = {"index": index, "status": "running", "wait": wait}
            done[index:] = [item]
            self.runs.progress_node(run.summary.id, node.key, {"items": done})
            step = Step(
                run.workspace_id,
                run.summary.id,
                f"{node.key}:{index}",
                kind,
                inner.get("settings", {}),
                item_scope(scope, items[index], index),
                earlier=wait,
                workflow_id=run.summary.workflow_id,
            )
            try:
                done[index] = {"index": index, "status": "succeeded", "output": item_output(run_step(step, self.steps))}
            except NodeWaitingError as waiting:
                done[index] = {"index": index, "status": "waiting", "wait": waiting.outputs}
                raise NodeWaitingError(waiting.waiting_on, {"items": done}, waiting.then) from waiting
            except NodeFailedError as error:
                done[index] = {"index": index, "status": "failed", "error": error.code}
                if not skip:
                    self.runs.progress_node(run.summary.id, node.key, {"items": done})
                    raise
            self.runs.progress_node(run.summary.id, node.key, {"items": done})
        return _collected(done, flatten=bool(node.settings.get("flatten")))

    def _loop(self, run: RunRecord, node: Node, scope: Mapping[str, Any], earlier: NodeRun | None) -> NodeResult:
        """Run the step round after round until `until` holds (spec P4-10). Between rounds the run waits without a
        worker; a step that waits (an agent) keeps the loop in the same round."""
        settings = node.settings
        inner, kind = settings["step"], NodeType(settings["step"]["type"])
        until = settings.get("until", {})
        pause, limit = int(settings.get("wait_seconds", 30)), int(settings.get("max_rounds", 10))
        state = dict(earlier.outputs) if earlier else {}
        resuming = state.get("phase") == "step"
        number = int(state.get("round", 0))
        while True:
            if not resuming:
                number += 1
            here = {**scope, "round": number}
            self.runs.progress_node(run.summary.id, node.key, {"round": number, "phase": "step"})
            step = Step(
                run.workspace_id,
                run.summary.id,
                f"{node.key}:{number}",
                kind,
                inner.get("settings", {}),
                here,
                earlier=state.get("wait", {}) if resuming else {},
                workflow_id=run.summary.workflow_id,
            )
            resuming = False
            try:
                result = run_step(step, self.steps)
            except NodeWaitingError as waiting:
                kept = {"round": number, "phase": "step", "wait": waiting.outputs}
                raise NodeWaitingError(waiting.waiting_on, kept, waiting.then) from waiting
            outputs = dict(result.outputs)
            checked = {**here, "result": outputs}
            if _holds(until, checked):
                return NodeResult({"result": outputs, "rounds": number}, "out")
            if number >= limit:
                if settings.get("on_limit", "fail") == "continue":
                    return NodeResult({"result": outputs, "rounds": number, "limit_reached": True}, "out")
                raise NodeFailedError("loop_limit_reached", f"The condition was not met after {number} rounds.")
            if pause and self.steps.later is not None:
                kept = {"round": number, "phase": "pause", "last": outputs}
                raise NodeWaitingError(uuid4(), kept, then=partial(self.steps.later, run.summary.id, pause))
            if pause:
                self.sleep(pause)

    def _first_open_item(
        self, run: RunRecord, node: Node, done: list[dict[str, Any]], kind: NodeType, *, skip: bool
    ) -> int:
        """Where to go on: the item that waited or was cut off, unless it was a tool call that may have happened."""
        if not done or done[-1].get("status") not in {"running", "waiting"}:
            return len(done)
        last = done[-1]
        if last["status"] == "running" and kind is NodeType.TOOL and not last.get("wait"):
            done[-1] = {"index": last["index"], "status": "failed", "error": UNKNOWN_OUTCOME.code}
            self.runs.progress_node(run.summary.id, node.key, {"items": done})
            if not skip:
                raise UNKNOWN_OUTCOME
            return len(done)
        return len(done) - 1

    def _fail(self, run: RunRecord, node: Node, error: NodeFailedError, inside: Inside | None = None) -> bool:
        follows = can_fail(node) and node.settings.get("on_error") == ON_ERROR_BRANCH
        self.runs.fail_node(run.summary.id, _stored_key(node, inside), error, ERROR if follows else None)
        if follows:
            return True
        if inside:
            raise error
        self._finish(run, WorkflowRunStatus.FAILED, {}, error)
        return False


def _stored_key(node: Node, inside: Inside | None) -> str:
    return (inside.prefix if inside else "") + node.key


def _broken(nodes: Mapping[str, NodeRun]) -> NodeFailedError | None:
    """The failure that ends the run or the pass: a failed step without an error branch."""
    failed = next((n for n in nodes.values() if n.status is NodeRunStatus.FAILED and n.handle is None), None)
    return NodeFailedError(failed.error_code or "internal_error", failed.error_message or "") if failed else None


def _runs_agent(node: Mapping[str, Any]) -> bool:
    """Whether a stored node is an agent step, or an older For-each or Loop around one."""
    step = node.get("settings", {}).get("step") or {}
    return NodeType.AGENT in (node.get("type"), step.get("type"))


def _missing_value(error: VariableMissingError) -> NodeFailedError:
    return NodeFailedError("variable_missing", f"No value for {error.reference}.")


def _batches(settings: Mapping[str, Any], scope: Mapping[str, Any], limit: int) -> list[Any]:
    """What a For-each goes through: the items, or lists of `batch_size` items."""
    try:
        items = items_of(settings, scope, limit)
    except VariableMissingError as error:
        raise _missing_value(error) from error
    size = settings.get("batch_size")
    if not size:
        return items
    if size > limit:
        raise NodeFailedError("invalid_batch_size")
    return [items[i : i + size] for i in range(0, len(items), size)]


def _collected(done: list[dict[str, Any]], *, flatten: bool) -> NodeResult:
    results = [item["output"] for item in done if item["status"] == "succeeded"]
    if flatten:
        results = [value for row in results for value in (row if isinstance(row, list) else [row])]
    return NodeResult({"results": results, "items": done}, OUT)


def _holds(condition: Mapping[str, Any], scope: Mapping[str, Any]) -> bool:
    return all_or_any(
        str(condition.get("match", "all")),
        [
            evaluate_rule(rule["operator"], fill(rule["left"], scope), fill(str(rule.get("right", "")), scope))
            for rule in condition.get("rules", [])
        ],
    )


def _last_result(nodes: Mapping[str, NodeRun]) -> NodeResult:
    """The step that succeeded last."""
    done = [(n.finished_at, key) for key, n in nodes.items() if n.status is NodeRunStatus.SUCCEEDED and n.finished_at]
    return NodeResult(nodes[max(done)[1]].outputs if done else {}, OUT)


def _without_running(run: RunRecord, node: Node, ports: Mapping[str, Mapping[str, Any]]) -> NodeResult | None:
    """The result of a node that does not run: test data stands in for it, or it is disabled and passes its input."""
    if mock := run.execution.get("mocks", {}).get(node.key):
        handle = next(iter(mock))
        return NodeResult(mock[handle], handle, ports=mock)
    return NodeResult(dict(ports.get("in", {})), OUT) if node.disabled else None


def _unknown_outcome(node: Node, state: NodeRun) -> NodeFailedError | None:
    """The failure of a step whose action may have happened, or None when running it again is safe."""
    if node.type is NodeType.REPLY:  # one that asked and got its answer sends nothing more
        return None if state.outputs.get("request_id") else DELIVERY_UNKNOWN
    if node.type is NodeType.SEND:
        return None if node.settings.get("operation") == "edit" else DELIVERY_UNKNOWN
    if node.type is NodeType.LOOP:
        return UNKNOWN_OUTCOME if _step_type(node) is NodeType.TOOL else None
    if node.type in OWN_RECOVERY or effect_of(node) is not Effect.WRITE:
        return None
    return UNKNOWN_OUTCOME


def _step_type(node: Node) -> NodeType | None:
    step = node.settings.get("step")
    try:
        return NodeType(step["type"]) if isinstance(step, Mapping) else None
    except (KeyError, ValueError):
        return None


def _start_of(graph: Graph) -> Node:
    return next(node for node in graph.nodes if node.type is NodeType.START)


def _checked_inputs(graph: Graph, values: Mapping[str, Any]) -> dict[str, Any]:
    """`values` as the Start step's fields want them. Raises `InvalidInputsError`."""
    schema = _start_of(graph).settings.get("inputs")
    try:
        return check_values(schema, values) if schema else {}
    except InputProblemError as error:
        raise InvalidInputsError(str(error)) from error


def _finished(graph: Graph, nodes: Mapping[str, NodeRun]) -> dict[str, Finished]:
    finished: dict[str, Finished] = {}
    for key, node in nodes.items():
        if key not in graph.by_key or node.status in {NodeRunStatus.RUNNING, NodeRunStatus.WAITING}:
            continue
        finished[key] = Finished(handle=node.handle, handles=frozenset(node.ports))
    return finished


def _bindings(
    run: RunRecord, node: Node, nodes: Mapping[str, NodeRun], graph: Graph
) -> tuple[dict[str, Any], dict[str, Mapping[str, Any]]]:
    scope = _scope(run, nodes)
    ports: dict[str, Mapping[str, Any]] = {}
    for edge in graph.incoming(node.key):
        source = nodes.get(edge.source)
        if source is None or source.key not in scope:
            continue
        if source.ports:
            if edge.handle not in source.ports:
                continue
            scope[source.key] = source.ports[edge.handle]
        elif source.handle != edge.handle:
            continue
        ports[edge.target_port] = scope[source.key]
    binding = node.settings.get("source") or (node.settings.get("structured") or {}).get("source")
    if isinstance(binding, Mapping) and isinstance(binding.get("node_key"), str):
        origin = nodes.get(binding["node_key"])
        if origin and origin.ports:
            port = str(binding.get("port", "out"))
            if port != "out" or "out" in origin.ports:
                scope[origin.key] = origin.ports.get(port, {})
    return scope, ports


def _scope(run: RunRecord, nodes: Mapping[str, NodeRun]) -> dict[str, Any]:
    scope: dict[str, Any] = {}
    for key, node in nodes.items():
        if node.status is NodeRunStatus.SUCCEEDED:
            scope[key] = dict(node.outputs)
        elif node.status is NodeRunStatus.FAILED and node.handle == ERROR:
            scope[key] = {
                "error": {
                    "code": node.error_code,
                    "message": node.error_message,
                    "node": key,
                    "attempt": node.attempts,
                }
            }
    scope.setdefault(_start_key(run), dict(run.start))
    return scope


def _start_key(run: RunRecord) -> str:
    return next(
        (node["key"] for node in run.graph.get("nodes", []) if node.get("type") == NodeType.START.value), "start"
    )


def _end_outputs(graph: Graph, nodes: Mapping[str, NodeRun]) -> dict[str, Any]:
    """What the End steps name. A workflow without one gives the outputs of the last step that ran."""
    outputs: dict[str, Any] = {}
    if not any(node.type is NodeType.END for node in graph.nodes):
        return dict(_last_result(nodes).outputs)
    for node in graph.nodes:
        run = nodes.get(node.key)
        if node.type is NodeType.END and run is not None and run.status is NodeRunStatus.SUCCEEDED:
            outputs.update(run.outputs)
    return outputs


def _inputs(node: Node, scope: Mapping[str, Any]) -> dict[str, Any]:
    per_row = {NodeType.FILTER, NodeType.SWITCH, NodeType.HTTP_REQUEST, NodeType.RSS_FEED_READ}
    if node.type in per_row or node.type in SERVICES:
        return dict(node.settings)
    return fill_all(dict(node.settings), scope) if node.type not in INNER_STEPS else {}


def _linked(graph: Graph, node: Node) -> bool:
    if node.type not in {NodeType.FILTER, NodeType.SWITCH}:
        return False
    binding = node.settings["source"]
    if len(binding["path"]) != 1:
        return False
    sources = producers(graph, binding["node_key"])
    return bool(sources) and all(
        binding["path"][0] in REGISTRY[source.type, source.version].collection_fields for source in sources
    )
