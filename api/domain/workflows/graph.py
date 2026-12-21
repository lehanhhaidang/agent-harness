"""A workflow's graph: its shape, how nodes connect, and how a run moves along edges (spec P4-05, items 2 and 11).
Pure functions.

Graphs and nodes declare independent versions. A node keeps its key when its title changes. An
edge is `{"source", "handle", "target"}`, from one of the source's output handles to another node.
"""

import re
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from enums.workflows import NodeType

NODE_KEY = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,39}$")
MAX_TITLE = 100
OUT, ERROR = "out", "error"
TRUE, FALSE = "true", "false"
APPROVED, REJECTED = "approved", "rejected"
ON_ERROR_BRANCH = "branch"
CAN_FAIL = frozenset({NodeType.AGENT, NodeType.LLM, NodeType.TOOL})
"""Node types with retry and the error branch settings."""


class GraphShapeError(ValueError):
    """The draft is not a graph at all; nothing is saved."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class Node:
    key: str
    type: NodeType
    title: str
    settings: Mapping[str, Any]
    position: Mapping[str, float]
    version: int = 1


@dataclass(frozen=True, slots=True)
class Edge:
    source: str
    handle: str
    target: str
    target_port: str = "in"


@dataclass(frozen=True, slots=True)
class Graph:
    nodes: tuple[Node, ...]
    edges: tuple[Edge, ...]
    notes: tuple[Mapping[str, Any], ...] = ()
    by_key: Mapping[str, Node] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "by_key", {node.key: node for node in self.nodes})

    def outgoing(self, key: str) -> tuple[Edge, ...]:
        return tuple(edge for edge in self.edges if edge.source == key)

    def incoming(self, key: str) -> tuple[Edge, ...]:
        return tuple(edge for edge in self.edges if edge.target == key)


@dataclass(frozen=True, slots=True)
class Problem:
    """One thing that blocks publishing, named by node and setting so the canvas can point at it."""

    code: str
    node: str | None = None
    setting: str | None = None


def parse(raw: Any, max_nodes: int) -> Graph:
    """The graph in `raw`, or `GraphShapeError` when it is not one: not an object, unknown node types, invalid or
    repeated keys, more than `max_nodes` nodes, or edges that are not three strings."""
    if not isinstance(raw, Mapping):
        raise GraphShapeError("not_an_object")
    if type(raw.get("version")) is not int or raw["version"] != 1:
        raise GraphShapeError("unsupported_graph_version")
    raw_nodes, raw_edges = raw.get("nodes"), raw.get("edges", [])
    if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
        raise GraphShapeError("not_lists")
    if len(raw_nodes) > max_nodes:
        raise GraphShapeError("too_many_nodes")
    nodes = tuple(_node(item) for item in raw_nodes)
    if len({node.key for node in nodes}) != len(nodes):
        raise GraphShapeError("duplicate_key")
    notes = raw.get("notes", [])
    if not isinstance(notes, list) or not all(
        isinstance(note, Mapping)
        and isinstance(note.get("text"), str)
        and all(_is_number(note.get(axis)) for axis in ("x", "y"))
        for note in notes
    ):
        raise GraphShapeError("invalid_notes")
    return Graph(
        notes=tuple({key: note[key] for key in ("text", "x", "y")} for note in notes),
        nodes=nodes,
        edges=tuple(_edge(item) for item in raw_edges),
    )


def _node(raw: Any) -> Node:
    if not isinstance(raw, Mapping):
        raise GraphShapeError("node_not_an_object")
    key, kind, title = raw.get("key"), raw.get("type"), raw.get("title", "")
    settings, position = raw.get("settings", {}), raw.get("position", {})
    if not isinstance(key, str) or not NODE_KEY.match(key):
        raise GraphShapeError("invalid_key")
    if not isinstance(kind, str) or kind not in NodeType._value2member_map_:
        raise GraphShapeError("unknown_type")
    version = raw.get("version")
    if type(version) is not int or version < 1:
        raise GraphShapeError("invalid_node_version")
    if not isinstance(title, str) or len(title) > MAX_TITLE:
        raise GraphShapeError("invalid_title")
    if not isinstance(settings, Mapping) or not isinstance(position, Mapping):
        raise GraphShapeError("invalid_settings")
    point = {axis: float(position.get(axis, 0)) for axis in ("x", "y") if _is_number(position.get(axis, 0))}
    if len(point) != 2:
        raise GraphShapeError("invalid_position")
    return Node(version=version, key=key, type=NodeType(kind), title=title, settings=dict(settings), position=point)


def _edge(raw: Any) -> Edge:
    if not isinstance(raw, Mapping):
        raise GraphShapeError("edge_not_an_object")
    if raw.get("target_port", "in") not in ("in", "a", "b"):
        raise GraphShapeError("invalid_target_port")
    parts = (raw.get("source"), raw.get("handle", OUT), raw.get("target"))
    if not all(isinstance(part, str) and part for part in parts):
        raise GraphShapeError("invalid_edge")
    return Edge(
        source=str(parts[0]), handle=str(parts[1]), target=str(parts[2]), target_port=raw.get("target_port", "in")
    )


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def dump(graph: Graph) -> dict[str, Any]:
    """The JSON form of `graph`, as stored."""
    return {
        "version": 1,
        "nodes": [
            {
                "version": node.version,
                "key": node.key,
                "type": node.type.value,
                "title": node.title,
                "position": dict(node.position),
                "settings": dict(node.settings),
            }
            for node in graph.nodes
        ],
        **({"notes": list(graph.notes)} if graph.notes else {}),
        "edges": [
            {
                **({"target_port": e.target_port} if e.target_port != "in" else {}),
                "source": e.source,
                "handle": e.handle,
                "target": e.target,
            }
            for e in graph.edges
        ],
    }


def handles(node: Node) -> frozenset[str]:
    """The output handles of `node`: one per branch, plus `error` when it follows its error branch."""
    if node.type in (NodeType.END, NodeType.STOP_ERROR):
        return frozenset()
    if node.type is NodeType.CONDITION:
        base = {TRUE, FALSE}
    elif node.type is NodeType.COMPARE_DATASETS:
        base = {"only_a", "same", "different", "only_b"}
    elif node.type is NodeType.SWITCH:
        rules = node.settings.get("rules")
        base = {"fallback"}
        if isinstance(rules, list):
            base.update(
                rule["handle"] for rule in rules if isinstance(rule, Mapping) and isinstance(rule.get("handle"), str)
            )
    elif node.type is NodeType.ASK and node.settings.get("kind") == "approval":
        base = {APPROVED, REJECTED}
    else:
        base = {OUT}
    if node.type in CAN_FAIL and node.settings.get("on_error") == ON_ERROR_BRANCH:
        base.add(ERROR)
    return frozenset(base)


def structure_problems(graph: Graph) -> list[Problem]:
    """Everything wrong with how the nodes connect (spec P4-05, item 10)."""
    problems: list[Problem] = []
    starts = [node for node in graph.nodes if node.type is NodeType.START]
    if len(starts) != 1:
        problems.append(Problem("one_start_needed"))
    if not any(node.type is NodeType.END for node in graph.nodes):
        problems.append(Problem("end_needed"))
    problems.extend(_edge_problems(graph))
    if _has_cycle(graph):
        problems.append(Problem("cycle"))
    if len(starts) == 1:
        reached = reachable(graph, starts[0].key)
        problems.extend(Problem("unreachable", node.key) for node in graph.nodes if node.key not in reached)
    return problems


def _pair_problems(graph: Graph) -> Iterable[Problem]:
    for node in graph.nodes:
        if node.type in (NodeType.MERGE, NodeType.COMPARE_DATASETS):
            for port in ("a", "b"):
                if sum(edge.target_port == port for edge in graph.incoming(node.key)) != 1:
                    yield Problem("pair_input_required", node.key, port)


def _edge_problems(graph: Graph) -> Iterable[Problem]:
    yield from _pair_problems(graph)
    seen: set[Edge] = set()
    for edge in graph.edges:
        source, target = graph.by_key.get(edge.source), graph.by_key.get(edge.target)
        if source is None or target is None:
            yield Problem("unknown_node", edge.source if source is None else edge.target)
            continue
        if edge.handle not in handles(source):
            yield Problem("unknown_handle", source.key, edge.handle)
        if target.type is NodeType.START or edge.source == edge.target:
            yield Problem("invalid_edge", target.key)
        ports = ("a", "b") if target.type in (NodeType.MERGE, NodeType.COMPARE_DATASETS) else ("in",)
        if edge.target_port not in ports:
            yield Problem("invalid_target_port", target.key, edge.target_port)
        if edge in seen:
            yield Problem("duplicate_edge", source.key)
        seen.add(edge)


def _known_edges(graph: Graph) -> list[Edge]:
    return [edge for edge in graph.edges if edge.source in graph.by_key and edge.target in graph.by_key]


def reachable(graph: Graph, start: str) -> set[str]:
    seen, queue = {start}, deque([start])
    while queue:
        for edge in graph.outgoing(queue.popleft()):
            if edge.target in graph.by_key and edge.target not in seen:
                seen.add(edge.target)
                queue.append(edge.target)
    return seen


def _has_cycle(graph: Graph) -> bool:
    """Kahn's algorithm: a cycle leaves nodes that never reach zero incoming edges."""
    edges = _known_edges(graph)
    waiting = {node.key: 0 for node in graph.nodes}
    for edge in edges:
        waiting[edge.target] += 1
    queue = deque(key for key, count in waiting.items() if count == 0)
    done = 0
    while queue:
        key = queue.popleft()
        done += 1
        for edge in edges:
            if edge.source == key:
                waiting[edge.target] -= 1
                if waiting[edge.target] == 0:
                    queue.append(edge.target)
    return done != len(graph.nodes)


def upstream(graph: Graph, key: str) -> set[str]:
    """Every node with a path to `key`, not including `key`."""
    seen: set[str] = set()
    queue = deque([key])
    while queue:
        for edge in graph.incoming(queue.popleft()):
            if edge.source in graph.by_key and edge.source not in seen:
                seen.add(edge.source)
                queue.append(edge.source)
    seen.discard(key)
    return seen


def sorted_keys(graph: Graph) -> Sequence[str]:
    """Node keys in an order where every node comes after the nodes before it. Assumes no cycle."""
    edges = _known_edges(graph)
    waiting = {node.key: 0 for node in graph.nodes}
    for edge in edges:
        waiting[edge.target] += 1
    queue = deque(node.key for node in graph.nodes if waiting[node.key] == 0)
    order: list[str] = []
    while queue:
        key = queue.popleft()
        order.append(key)
        for edge in edges:
            if edge.source == key:
                waiting[edge.target] -= 1
                if waiting[edge.target] == 0:
                    queue.append(edge.target)
    return order
