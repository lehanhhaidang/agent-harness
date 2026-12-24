"""Plan draft tests without running any node: what must run, and which earlier results, pins and samples stand in.

A test of one node goes back from it and stops at every node that already has data: a sample the admin typed, a pin,
or the result of an earlier test that still matches the draft. Only what lies between runs."""

import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Set
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from domain.workflows.checks import structure_problems
from domain.workflows.graph import ERROR, OUT, Graph, Node, Problem, children, dump, outer, sorted_keys, upstream
from domain.workflows.nodes import REGISTRY, costly, effect_of, handles, node_problems, outputs_of
from domain.workflows.variables import references, texts_in
from enums.workflows import Effect, NodeType
from services.workflows.contracts import InvalidWorkflowError, WorkflowsError
from services.workflows.run_contracts import Pin, RunLimits, StoredResult


class TestProblemError(WorkflowsError):
    def __init__(self, code: str) -> None:
        self.message = code
        super().__init__(code)


class Mode(StrEnum):
    NODE = "node"
    UNTIL = "until"
    """The same as `node`."""
    WORKFLOW = "workflow"


class Source(StrEnum):
    """Where a node of a test gets its data."""

    EXECUTE = "execute"
    PREVIOUS = "previous"
    PIN = "pin"
    SAMPLE = "sample"


class DraftTest(BaseModel, extra="forbid"):
    mode: Mode = Mode.WORKFLOW
    target: str | None = None
    inputs: dict[str, Any] = Field(default_factory=dict)
    body: dict[str, Any] | None = None
    message: str | None = Field(default=None, max_length=8000, description="A chat message that starts the test.")
    samples: dict[str, dict[str, Any]] = Field(
        default_factory=dict, description='Output per node key; `{"error": {...}}` makes the node fail.'
    )
    ignore_pins: bool = False
    fresh: bool = Field(default=False, description="Run every step again instead of using earlier results.")
    expected_draft_updated_at: datetime
    request_id: UUID | None = None
    plan_id: str | None = None
    confirm_actions: bool = False


@dataclass(frozen=True)
class PlanStep:
    key: str
    source: Source
    effect: Effect = Effect.NONE
    costly: bool = False
    run_id: UUID | None = None
    """The run an earlier result or a pin comes from."""
    finished_at: datetime | None = None


@dataclass(frozen=True)
class Plan:
    plan_id: str
    needs_confirmation: bool
    steps: list[PlanStep]
    """In the order they run."""

    def keys(self, source: Source) -> list[str]:
        return [step.key for step in self.steps if step.source is source]

    def writes(self) -> list[str]:
        return [step.key for step in self.steps if step.source is Source.EXECUTE and step.effect is Effect.WRITE]


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def signature(graph: Graph, node: Node) -> str:
    """Bind a fixture to the producing subgraph, excluding labels and positions."""
    keys = upstream(graph, node.key) | {node.key}
    keys |= {child.key for child in graph.nodes if child.parent in keys}
    return digest(
        [
            [
                (k, graph.by_key[k].type, graph.by_key[k].version, graph.by_key[k].settings, graph.by_key[k].disabled)
                for k in sorted(keys)
                if k in graph.by_key
            ],
            [(e.source, e.handle, e.target, e.target_port) for e in graph.edges if e.target in keys],
        ]
    )


_SECRET_NAME = re.compile(
    r"(?:^|_)(?:secret|passwords?|passwd|token|api_?key|private_key|authorization|cookies?|credentials?)$"
)
"""Names that end in a secret word. `max_tokens` and `token_count` hold numbers, so they stay readable."""
_WORD_START = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def _is_secret(name: str) -> bool:
    return bool(_SECRET_NAME.search(_WORD_START.sub("_", name).replace("-", "_").lower()))


def _clean(value: Any) -> Any:
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, dict):
        return {k: "[redacted]" if _is_secret(k) else _clean(v) for k, v in value.items()}
    return value


def fixture(node: Node, handle: str, data: dict[str, Any], limits: RunLimits) -> dict[str, Any]:
    definition = REGISTRY.get((node.type, node.version))
    if definition is None or node.type is NodeType.ASK or handle not in handles(node):
        raise TestProblemError("pin_schema_mismatch")
    if len(json.dumps(data).encode()) > limits.max_body_bytes:
        raise TestProblemError("payload_limit_exceeded")
    for name in (set(definition.collection_fields) & outputs_of(node)) - set(definition.ports):
        if not isinstance(data.get(name), list) or len(data[name]) > limits.max_items:
            raise TestProblemError("pin_schema_mismatch")
    if outputs_of(node) and not outputs_of(node).intersection(data):
        raise TestProblemError("pin_schema_mismatch")
    return _clean(data)


def _bindings(node: Node) -> list[tuple[str, str]]:
    settings = node.settings
    structured = settings.get("structured")
    values = [settings.get("source")]
    if isinstance(structured, Mapping):
        values.append(structured.get("source"))
    return [
        (source["node_key"], source.get("port", "out"))
        for source in values
        if isinstance(source, Mapping) and isinstance(source.get("node_key"), str)
    ]


def _check_pinned_ports(graph: Graph, execute: list[str], mocks: dict[str, dict[str, Any]]) -> None:
    """A partial fixture cannot imply a skipped or empty result on a different port."""
    for key in execute:
        required = [(edge.source, edge.handle) for edge in graph.incoming(key)]
        required.extend(_bindings(graph.by_key[key]))
        for source, handle in required:
            if source in mocks and handle not in mocks[source]:
                raise TestProblemError("test_input_required")


def sample(node: Node, data: dict[str, Any], limits: RunLimits) -> dict[str, dict[str, Any]]:
    """The ports a typed sample stands for. `{"error": {...}}` takes the error branch without calling anything."""
    if set(data) == {ERROR} and isinstance(data[ERROR], Mapping):
        if ERROR not in handles(node):
            raise TestProblemError("sample_error_needs_branch")
        code = str(data[ERROR].get("code", "simulated"))
        return {ERROR: {ERROR: {"code": code, "message": str(data[ERROR].get("message", ""))}}}
    return {OUT: fixture(node, OUT, data, limits)}


def _inputs_of(graph: Graph, key: str) -> list[str]:
    """The nodes `key` gets data from: those connected to it, and those its settings read."""
    node = graph.by_key[key]
    found = [edge.source for edge in graph.incoming(key)]
    for reader in () if node.disabled else (node, *children(graph, key).nodes):
        found.extend(ref.node for text in texts_in(reader.settings) for ref in references(text))
        found.extend(name for name, _ in _bindings(reader))
    return [name for name in dict.fromkeys(found) if name in graph.by_key and graph.by_key[name].parent is None]


def _execute(graph: Graph, key: str) -> PlanStep:
    """A container acts as its steps do together."""
    node = graph.by_key[key]
    parts = (node, *(() if node.disabled else children(graph, key).nodes))
    if missing := next((part for part in parts if (part.type, part.version) not in REGISTRY), None):
        raise InvalidWorkflowError([Problem("node_version_unavailable", missing.key)])
    effects = {effect_of(part) for part in parts}
    effect = next((found for found in (Effect.WRITE, Effect.READ) if found in effects), Effect.NONE)
    return PlanStep(key, Source.EXECUTE, effect, any(costly(part) for part in parts))


def signatures(graph: Graph, execute: Iterable[str], given: Set[str]) -> dict[str, str]:
    """The signatures a run stores with its results. A result made from pins or samples (`given`) gets none, so
    that test data never passes for a real result later."""
    return {key: signature(graph, graph.by_key[key]) for key in execute if not (given and upstream(graph, key) & given)}


def usable(graph: Graph, results: Mapping[str, StoredResult]) -> dict[str, StoredResult]:
    """The earlier results the draft may still use: made by the same settings, and after everything they read."""
    kept: dict[str, StoredResult] = {}
    for key in sorted_keys(outer(graph)):
        result = results.get(key)
        if result is None or result.signature != signature(graph, graph.by_key[key]):
            continue
        before = upstream(graph, key)
        if all(name in kept and kept[name].finished_at <= result.started_at for name in before):
            kept[key] = result
    return kept


@dataclass(frozen=True)
class Planner:
    graph: Graph
    limits: RunLimits
    now: datetime
    workflow_id: UUID
    account_id: UUID

    def _pinned_output(self, pin: Pin) -> dict[str, Any]:
        node = self.graph.by_key[pin.key]
        if pin.signature != signature(self.graph, node):
            raise TestProblemError("pin_schema_mismatch")
        if pin.updated_at < self.now - timedelta(days=self.limits.retention_days()):
            raise TestProblemError("test_data_expired")
        return fixture(node, pin.handle, pin.outputs, self.limits)

    def _given(
        self, request: DraftTest, pins: list[Pin]
    ) -> tuple[dict[str, dict[str, dict[str, Any]]], dict[str, PlanStep]]:
        """Samples and pins by node key, and the step each makes. The target always runs, so its own are left out."""
        target = self._target(request)
        ports: dict[str, dict[str, dict[str, Any]]] = {}
        steps: dict[str, PlanStep] = {}
        for key, data in request.samples.items():
            if key not in self.graph.by_key or self.graph.by_key[key].parent:
                raise TestProblemError("test_input_invalid")
            ports[key] = sample(self.graph.by_key[key], data, self.limits)
            steps[key] = PlanStep(key, Source.SAMPLE)
        for pin in [] if request.ignore_pins else pins:
            if pin.key in request.samples or pin.key not in self.graph.by_key or pin.key == target:
                continue
            if self.graph.by_key[pin.key].parent:
                continue
            ports.setdefault(pin.key, {})[pin.handle] = pin.outputs
            steps[pin.key] = PlanStep(pin.key, Source.PIN, run_id=pin.source_run_id, finished_at=pin.updated_at)
        return ports, steps

    def _target(self, request: DraftTest) -> str | None:
        """Testing a step inside a container runs the container: the step needs an item or a round."""
        node = self.graph.by_key.get(request.target or "")
        return (node.parent or node.key) if node else request.target

    def _steps(
        self, request: DraftTest, given: Mapping[str, PlanStep], earlier: Mapping[str, StoredResult]
    ) -> dict[str, PlanStep]:
        graph = self.graph
        if request.mode is not Mode.WORKFLOW and request.target not in graph.by_key:
            raise TestProblemError("test_target_required")
        target = self._target(request)
        pending = list(outer(graph).by_key) if request.mode is Mode.WORKFLOW else [str(target)]
        steps: dict[str, PlanStep] = {}
        while pending:
            key = pending.pop()
            if key in steps:
                continue
            if key in given:
                steps[key] = given[key]
            elif key in earlier and key != target:
                steps[key] = PlanStep(
                    key, Source.PREVIOUS, run_id=earlier[key].run_id, finished_at=earlier[key].finished_at
                )
            else:
                steps[key] = _execute(graph, key)
                pending.extend(_inputs_of(graph, key))
        return {key: steps[key] for key in sorted_keys(graph) if key in steps}

    def plan(
        self, request: DraftTest, pins: list[Pin], results: Mapping[str, StoredResult]
    ) -> tuple[Plan, dict[str, Any]]:
        """`results`: the newest result per node of the admin's own tests."""
        graph = self.graph
        if problems := structure_problems(graph):
            raise InvalidWorkflowError(problems)
        whole = request.mode is Mode.WORKFLOW or request.fresh
        if request.inputs or request.body:  # new input for Start: nothing made from the old one holds
            results = {key: value for key, value in results.items() if graph.by_key[key].type is not NodeType.START}
        ports, given = self._given(request, pins)
        earlier = {} if whole else usable(graph, results)
        steps = self._steps(request, given, earlier)
        for pin in pins:
            if steps.get(pin.key) and steps[pin.key].source is Source.PIN:
                ports[pin.key][pin.handle] = self._pinned_output(pin)
        given_ports = {key: value for key, value in ports.items() if key in steps}
        execute = [step.key for step in steps.values() if step.source is Source.EXECUTE]
        running = {node.key for node in graph.nodes if (node.parent or node.key) in execute}
        if problems := [p for p in node_problems(graph) if p.node in running]:
            raise InvalidWorkflowError(problems)
        _check_pinned_ports(graph, sorted(running), given_ports)
        reused = {key: earlier[key] for key, step in steps.items() if step.source is Source.PREVIOUS}
        payload = request.model_dump(mode="json", exclude={"plan_id", "confirm_actions", "request_id"})
        used = [(key, result.run_id, result.finished_at) for key, result in reused.items()]
        plan_id = digest([self.workflow_id, self.account_id, payload, dump(graph), given_ports, used])
        plan = Plan(plan_id, any(step.effect is Effect.WRITE for step in steps.values()), list(steps.values()))
        mocks = {**given_ports, **{key: result.ports for key, result in reused.items() if not result.skipped}}
        origins = {
            key: dict.fromkeys(mocks[key], str(step.run_id))
            for key, step in steps.items()
            if step.run_id and key in mocks
        }
        execution = {
            "execute": execute,
            "mocks": mocks,
            "skipped": [key for key, result in reused.items() if result.skipped],
            "sources": {key: step.source.value for key, step in steps.items() if step.source is not Source.EXECUTE},
            "origins": origins,
            "signatures": signatures(graph, execute, given_ports.keys()),
            "plan_id": plan_id,
        }
        return plan, execution


def selected(graph: Graph, execution: Mapping[str, Any]) -> Graph:
    if "execute" not in execution:
        return graph
    execute = set(execution["execute"])
    keys = execute | set(execution["mocks"]) | set(execution.get("skipped", []))
    inside = {n.key for n in graph.nodes if n.parent in execute}
    return Graph(
        tuple(n for n in graph.nodes if n.key in keys | inside),
        tuple(e for e in graph.edges if e.source in keys | inside and e.target in execute | inside),
    )
