"""Plan draft tests against immutable fixtures, without invoking any workflow nodes."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from domain.workflows.checks import structure_problems
from domain.workflows.graph import Graph, Node, dump, sorted_keys, upstream
from domain.workflows.nodes import REGISTRY, handles, node_problems, outputs_of
from domain.workflows.variables import references, texts_in
from enums.workflows import NodeType
from services.workflows.contracts import InvalidWorkflowError, WorkflowsError
from services.workflows.run_contracts import Pin, RunLimits


class TestProblemError(WorkflowsError):
    def __init__(self, code: str) -> None:
        self.message = code
        super().__init__(code)


class Mode(StrEnum):
    NODE = "node"
    UNTIL = "until"
    WORKFLOW = "workflow"


class DraftTest(BaseModel, extra="forbid"):
    mode: Mode = Mode.WORKFLOW
    target: str | None = None
    inputs: dict[str, Any] = Field(default_factory=dict)
    body: dict[str, Any] | None = None
    samples: dict[str, dict[str, Any]] = Field(default_factory=dict)
    ignore_pins: bool = False
    expected_draft_updated_at: datetime
    request_id: UUID | None = None
    plan_id: str | None = None
    confirm_actions: bool = False


@dataclass(frozen=True)
class Plan:
    plan_id: str
    execute: list[str]
    reuse: list[str]
    actions: list[str]
    costly: list[str]


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def signature(graph: Graph, node: Node) -> str:
    """Bind a fixture to the producing subgraph, excluding labels and positions."""
    keys = upstream(graph, node.key) | {node.key}
    return digest(
        [
            [
                (k, graph.by_key[k].type, graph.by_key[k].version, graph.by_key[k].settings)
                for k in sorted(keys)
                if k in graph.by_key
            ],
            [(e.source, e.handle, e.target, e.target_port) for e in graph.edges if e.target in keys],
        ]
    )


def _clean(value: Any) -> Any:
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, dict):
        return {
            k: "[redacted]"
            if any(
                s in k.lower() for s in ("secret", "password", "token", "api_key", "apikey", "authorization", "cookie")
            )
            else _clean(v)
            for k, v in value.items()
        }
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


def _needed(graph: Graph, request: DraftTest, available: set[str]) -> set[str]:
    if request.mode == Mode.WORKFLOW:
        return set(graph.by_key)
    if request.target not in graph.by_key or not request.target:
        raise TestProblemError("test_target_required")
    if request.target in available:
        raise TestProblemError("target_pinned")
    needed: set[str] = set()
    pending = [request.target]
    while pending:
        key = pending.pop()
        if key in needed:
            continue
        needed.add(key)
        if key in available:
            continue
        if request.mode == Mode.NODE and key != request.target and graph.by_key[key].type is not NodeType.START:
            raise TestProblemError("test_input_required")
        pending.extend(edge.source for edge in graph.incoming(key))
        pending.extend(
            ref.node
            for text in texts_in(graph.by_key[key].settings)
            for ref in references(text)
            if ref.node in graph.by_key
        )
        pending.extend(name for name, _ in _bindings(graph.by_key[key]) if name in graph.by_key)
    return needed


def has_effect(node: Node) -> bool:
    if node.type in {NodeType.FOR_EACH, NodeType.LOOP}:
        return node.settings["step"]["type"] != NodeType.LLM
    return REGISTRY[node.type, node.version].effect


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
        if pin.updated_at < self.now - timedelta(days=self.limits.retention_days):
            raise TestProblemError("test_data_expired")
        return fixture(node, pin.handle, pin.outputs, self.limits)

    def plan(self, request: DraftTest, pins: list[Pin]) -> tuple[Plan, dict[str, Any]]:
        graph = self.graph
        if problems := structure_problems(graph):
            raise InvalidWorkflowError(problems)
        active = [] if request.ignore_pins else [p for p in pins if p.key not in request.samples]
        keys = _needed(graph, request, {p.key for p in active} | set(request.samples))
        mocks: dict[str, dict[str, Any]] = {}
        sources = {}
        origins: dict[str, dict[str, str]] = {}
        for pin in active:
            if pin.key not in keys:
                continue
            mocks.setdefault(pin.key, {})[pin.handle] = self._pinned_output(pin)
            sources[pin.key] = "pin"
            if pin.source_run_id:
                origins.setdefault(pin.key, {})[pin.handle] = str(pin.source_run_id)
        for key, data in request.samples.items():
            if key not in keys:
                raise TestProblemError("test_input_invalid")
            mocks[key] = {"out": fixture(graph.by_key[key], "out", data, self.limits)}
            sources[key] = "sample"
        execute = [k for k in sorted_keys(graph) if k in keys and k not in mocks]
        if problems := [p for p in node_problems(graph) if p.node in execute]:
            raise InvalidWorkflowError(problems)
        _check_pinned_ports(graph, execute, mocks)
        actions = [k for k in execute if has_effect(graph.by_key[k])]
        if actions and mocks:
            raise TestProblemError("mock_action_forbidden")
        costly = [
            k
            for k in execute
            if graph.by_key[k].type
            in {NodeType.LLM, NodeType.AGENT, NodeType.EXECUTE_WORKFLOW, NodeType.LOOP, NodeType.FOR_EACH}
        ]
        payload = request.model_dump(mode="json", exclude={"plan_id", "confirm_actions", "request_id"})
        plan_id = digest(
            [
                self.workflow_id,
                self.account_id,
                payload,
                dump(graph),
                [(p.key, p.handle, p.updated_at) for p in active],
                mocks,
            ]
        )
        execution = {"execute": execute, "mocks": mocks, "sources": sources, "origins": origins, "plan_id": plan_id}
        return Plan(plan_id, execute, list(mocks), actions, costly), execution


def selected(graph: Graph, execution: Mapping[str, Any]) -> Graph:
    if "execute" not in execution:
        return graph
    execute = set(execution["execute"])
    keys = execute | set(execution["mocks"])
    return Graph(
        tuple(n for n in graph.nodes if n.key in keys),
        tuple(e for e in graph.edges if e.source in keys and e.target in execute),
    )
