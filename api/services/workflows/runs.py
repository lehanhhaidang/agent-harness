"""Starting, following, and stopping workflow runs, and the worker that moves a run along (spec P4-05, 11-15).

A run is moved by one worker at a time (`RunLock`). The worker runs one ready node after another, storing each
node's result as it ends, so a worker that dies leaves a run another worker can continue after the last stored node.
"""

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from domain.inputs.forms import InputProblemError, check_values
from domain.workflows.checks import publish_problems
from domain.workflows.graph import CAN_FAIL, ERROR, ON_ERROR_BRANCH, Graph, Node, parse
from domain.workflows.scheduling import Finished, next_nodes
from domain.workflows.values import VariableMissingError, fill_all
from enums.audit import AuditAction, AuditActor
from enums.workflows import NodeRunStatus, NodeType, RunTrigger, WorkflowRunStatus
from libs.caller import AdminCaller
from services.audit.contracts import AuditLog, NewAuditEvent
from services.workflows.contracts import (
    InvalidWorkflowError,
    NotPublishedError,
    WorkflowId,
    WorkflowLimits,
    WorkflowStore,
)
from services.workflows.run_contracts import (
    TERMINAL,
    InvalidInputsError,
    NewRun,
    NodeFailedError,
    NodeResult,
    NodeRun,
    NodeWaitingError,
    RunLock,
    RunQueue,
    RunRecord,
    RunSummary,
    StartRequest,
    TooManyRunsError,
    WorkflowRunId,
    WorkflowRunStore,
)
from services.workflows.steps import Step, StepTools, item_output, item_scope, items_of, run_step

UNKNOWN_OUTCOME = NodeFailedError(
    "tool_outcome_unknown",
    "The worker stopped during this tool call, so it may or may not have happened. It was not repeated.",
)
MAX_LISTED = 100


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
    sleep: Callable[[float], None] = time.sleep

    # ---------- the Admin UI ----------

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
        graph = parse(raw, self.graph_limits.max_nodes(caller.workspace_id))
        problems = publish_problems(graph)
        if problems:
            raise InvalidWorkflowError(problems)
        trigger = RunTrigger.TEST if request.test else RunTrigger.MANUAL
        start = self._start_outputs(graph, request, trigger)
        if self.runs.count_queued(caller.workspace_id, workflow_id) >= self.steps.limits.max_queued:
            raise TooManyRunsError
        new = NewRun(workflow_id, version, trigger, raw, start, caller.account_id)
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
        start = next(node for node in graph.nodes if node.type is NodeType.START)
        schema = start.settings.get("inputs")
        try:
            inputs = check_values(schema, request.inputs) if schema else {}
        except InputProblemError as error:
            raise InvalidInputsError(str(error)) from error
        return {
            "inputs": inputs,
            "body": dict(request.body or {}),
            "time": self.clock().isoformat(),
            "trigger": trigger.value,
        }

    def recent(
        self, caller: AdminCaller, workflow_id: WorkflowId, status: WorkflowRunStatus | None, limit: int = 50
    ) -> list[RunSummary]:
        self.workflows.get(caller.workspace_id, workflow_id)
        return self.runs.recent(caller.workspace_id, workflow_id, status, max(1, min(limit, MAX_LISTED)))

    def get(self, caller: AdminCaller, run_id: WorkflowRunId) -> tuple[RunRecord, list[NodeRun]]:
        run = self.runs.get(caller.workspace_id, run_id)
        return run, self.runs.node_runs(run_id)

    def stop(self, caller: AdminCaller, run_id: WorkflowRunId) -> None:
        self.runs.request_stop(caller.workspace_id, run_id)

    # ---------- the worker ----------

    def advance(self, run_id: WorkflowRunId) -> bool:
        """Move the run as far as it goes. False when another worker holds it, so the task should try again."""
        with self.lock.hold(run_id) as held:
            if not held:
                return False
            run = self.runs.load(run_id)
            if run is None or run.summary.status in TERMINAL:
                return True
            if run.stop_requested:
                self.runs.finish(run_id, WorkflowRunStatus.STOPPED, {})
                return True
            if self.runs.mark_running(run_id):
                self._drive(run)
            return True

    def continue_after(self, waiting_on: UUID) -> None:
        """An agent run or a request a node waits on has ended: queue its run again."""
        run_id = self.runs.run_waiting_on(waiting_on)
        if run_id is not None:
            self.queue.enqueue(run_id)

    def fail_unexpectedly(self, run_id: WorkflowRunId) -> None:
        """Called by the task when `advance` raised: end the run as failed. No-op once it ended."""
        self.runs.finish(run_id, WorkflowRunStatus.FAILED, {}, NodeFailedError("internal_error", "The run failed."))

    def _drive(self, run: RunRecord) -> None:
        graph = parse(run.graph, len(run.graph.get("nodes", [])) or 1)
        while True:
            current = self.runs.load(run.summary.id)
            if current is None or current.summary.status in TERMINAL:
                return
            if current.stop_requested:
                self.runs.finish(run.summary.id, WorkflowRunStatus.STOPPED, _end_outputs(graph, self._nodes(run)))
                return
            if current.summary.working_ms > self.steps.limits.max_working_seconds * 1000:
                timeout = NodeFailedError("run_timeout", "The run took longer than allowed.")
                self.runs.finish(run.summary.id, WorkflowRunStatus.FAILED, {}, timeout)
                return
            nodes = self._nodes(run)
            if not self._recover(current, graph, nodes):
                return
            following = next_nodes(graph, _finished(graph, nodes), frozenset())
            if following.skipped:
                self.runs.skip_nodes(current, following.skipped)
            if not following.ready:
                self.runs.finish(run.summary.id, WorkflowRunStatus.SUCCEEDED, _end_outputs(graph, nodes))
                return
            if not self._run_node(current, graph.by_key[following.ready[0]], nodes):
                return

    def _nodes(self, run: RunRecord) -> dict[str, NodeRun]:
        return {node.key: node for node in self.runs.node_runs(run.summary.id)}

    def _recover(self, run: RunRecord, graph: Graph, nodes: Mapping[str, NodeRun]) -> bool:
        """A Tool node left `running` by a dead worker fails rather than call the tool again."""
        for key, node in nodes.items():
            if node.status is NodeRunStatus.RUNNING and graph.by_key[key].type is NodeType.TOOL:
                return self._fail(run, graph.by_key[key], UNKNOWN_OUTCOME)
        return True

    def _run_node(self, run: RunRecord, node: Node, nodes: Mapping[str, NodeRun]) -> bool:
        """Run one node and store its result. False when the run ended because of it."""
        scope = _scope(run, nodes)
        try:
            inputs = fill_all(dict(node.settings), scope) if node.type is not NodeType.FOR_EACH else {}
        except VariableMissingError as error:
            self.runs.begin_node(run, node.key, {})
            return self._fail(run, node, NodeFailedError("variable_missing", f"No value for {error.reference}."))
        attempts = 1 + int(node.settings.get("retry", 0)) if node.type in CAN_FAIL else 1
        started = time.monotonic()
        earlier = nodes.get(node.key)
        waited = earlier is not None and earlier.status is NodeRunStatus.WAITING
        for attempt in range(1, attempts + 1):
            if waited and attempt == 1:
                self.runs.rerun_node(run.summary.id, node.key)
            else:
                self.runs.begin_node(run, node.key, inputs)
            try:
                result = self._execute(run, node, scope, earlier if waited and attempt == 1 else None, attempt)
            except NodeWaitingError as waiting:
                self.runs.add_working_ms(run.summary.id, int((time.monotonic() - started) * 1000))
                self.runs.wait_node(run.summary.id, node.key, waiting.waiting_on, waiting.outputs)
                if waiting.then is not None:
                    waiting.then()
                return False
            except NodeFailedError as error:
                if attempt < attempts:
                    self.sleep(self.steps.limits.retry_seconds)
                    continue
                self.runs.add_working_ms(run.summary.id, int((time.monotonic() - started) * 1000))
                return self._fail(run, node, error)
            self.runs.add_working_ms(run.summary.id, int((time.monotonic() - started) * 1000))
            self.runs.finish_node(run.summary.id, node.key, result)
            return True
        return True  # pragma: no cover - the loop always returns

    def _execute(
        self, run: RunRecord, node: Node, scope: Mapping[str, Any], earlier: NodeRun | None, attempt: int
    ) -> NodeResult:
        if node.type is NodeType.FOR_EACH:
            return self._for_each(run, node, scope, earlier)
        step = Step(
            run.workspace_id,
            run.summary.id,
            node.key,
            node.type,
            node.settings,
            scope,
            attempt,
            earlier=dict(earlier.outputs) if earlier else {},
            workflow_id=run.summary.workflow_id,
        )
        return run_step(step, self.steps)

    def _for_each(self, run: RunRecord, node: Node, scope: Mapping[str, Any], earlier: NodeRun | None) -> NodeResult:
        """Items one after another, each stored as it ends; a worker taking over continues after the last one, and
        an item that waits for an agent or a person makes the whole node wait."""
        try:
            items = items_of(node.settings, scope, self.steps.limits.max_items)
        except VariableMissingError as error:
            raise NodeFailedError("variable_missing", f"No value for {error.reference}.") from error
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
        results = [item["output"] for item in done if item["status"] == "succeeded"]
        return NodeResult({"results": results, "items": done}, "out")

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

    def _fail(self, run: RunRecord, node: Node, error: NodeFailedError) -> bool:
        follows = node.type in CAN_FAIL and node.settings.get("on_error") == ON_ERROR_BRANCH
        self.runs.fail_node(run.summary.id, node.key, error, ERROR if follows else None)
        if follows:
            return True
        self.runs.finish(run.summary.id, WorkflowRunStatus.FAILED, {}, error)
        return False


def _finished(graph: Graph, nodes: Mapping[str, NodeRun]) -> dict[str, Finished]:
    finished: dict[str, Finished] = {}
    for key, node in nodes.items():
        if key not in graph.by_key or node.status in {NodeRunStatus.RUNNING, NodeRunStatus.WAITING}:
            continue
        finished[key] = Finished(handle=node.handle)
    return finished


def _scope(run: RunRecord, nodes: Mapping[str, NodeRun]) -> dict[str, Any]:
    scope: dict[str, Any] = {}
    for key, node in nodes.items():
        if node.status is NodeRunStatus.SUCCEEDED:
            scope[key] = dict(node.outputs)
        elif node.status is NodeRunStatus.FAILED and node.handle == ERROR:
            scope[key] = {"error": {"code": node.error_code, "message": node.error_message}}
    scope.setdefault(_start_key(run), dict(run.start))
    return scope


def _start_key(run: RunRecord) -> str:
    return next(
        (node["key"] for node in run.graph.get("nodes", []) if node.get("type") == NodeType.START.value), "start"
    )


def _end_outputs(graph: Graph, nodes: Mapping[str, NodeRun]) -> dict[str, Any]:
    outputs: dict[str, Any] = {}
    for node in graph.nodes:
        run = nodes.get(node.key)
        if node.type is NodeType.END and run is not None and run.status is NodeRunStatus.SUCCEEDED:
            outputs.update(run.outputs)
    return outputs
