"""A workflow's graph: its shape, how nodes connect, and how a run moves along edges (spec P4-05, items 2 and 11).
Pure functions.

Graphs and nodes declare independent versions. A node keeps its key when its title changes. An
edge is `{"source", "handle", "target"}`, from one of the source's output handles to another node.
"""

import re
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from enums.workflows import NodeType, RunTrigger

NODE_KEY = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,39}$")
NOTE_COLOR = re.compile(r"^[a-z0-9_-]{1,20}$")
"""A color name; the canvas decides what it looks like."""
MAX_TITLE = 100
OUT, ERROR = "out", "error"
TRUE, FALSE = "true", "false"
APPROVED, REJECTED = "approved", "rejected"
ON_ERROR_BRANCH = "branch"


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
    disabled: bool = False
    """Passes its input on without running."""
    parent: str | None = None
    """The container the node sits in; its position is relative to that container."""
    size: Mapping[str, float] | None = None
    """`width` and `height` of a container on the canvas."""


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
    if not isinstance(notes, list):
        raise GraphShapeError("invalid_notes")
    return Graph(
        notes=tuple(_note(note) for note in notes),
        nodes=nodes,
        edges=tuple(_edge(item) for item in raw_edges),
    )


def _note(raw: Any) -> dict[str, Any]:
    if (
        not isinstance(raw, Mapping)
        or not isinstance(raw.get("text"), str)
        or not all(_is_number(raw.get(axis)) for axis in ("x", "y"))
        or not all(_is_length(raw[side]) for side in ("width", "height") if side in raw)
        or ("color" in raw and not (isinstance(raw["color"], str) and NOTE_COLOR.match(raw["color"])))
    ):
        raise GraphShapeError("invalid_notes")
    return {key: raw[key] for key in ("text", "x", "y", "color", "width", "height") if key in raw}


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
    disabled, parent, size = raw.get("disabled", False), raw.get("parent"), raw.get("size")
    if not isinstance(disabled, bool) or not (parent is None or (isinstance(parent, str) and NODE_KEY.match(parent))):
        raise GraphShapeError("invalid_node")
    if size is not None and not (
        isinstance(size, Mapping) and all(_is_length(size.get(side)) for side in ("width", "height"))
    ):
        raise GraphShapeError("invalid_size")
    return Node(
        version=version,
        key=key,
        type=NodeType(kind),
        title=title,
        settings=dict(settings),
        position=point,
        disabled=disabled,
        parent=parent,
        size=None if size is None else {side: float(size[side]) for side in ("width", "height")},
    )


def _edge(raw: Any) -> Edge:
    if not isinstance(raw, Mapping):
        raise GraphShapeError("edge_not_an_object")
    if not isinstance(raw.get("target_port", "in"), str) or not raw.get("target_port", "in"):
        raise GraphShapeError("invalid_target_port")
    parts = (raw.get("source"), raw.get("handle", OUT), raw.get("target"))
    if not all(isinstance(part, str) and part for part in parts):
        raise GraphShapeError("invalid_edge")
    return Edge(
        source=str(parts[0]), handle=str(parts[1]), target=str(parts[2]), target_port=raw.get("target_port", "in")
    )


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _is_length(value: Any) -> bool:
    return _is_number(value) and value > 0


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
                **({"disabled": True} if node.disabled else {}),
                **({"parent": node.parent} if node.parent else {}),
                **({"size": dict(node.size)} if node.size else {}),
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


def children(graph: Graph, key: str) -> Graph:
    """The steps inside the container `key`, and how they connect."""
    return _part(graph, {node.key for node in graph.nodes if node.parent == key})


def outer(graph: Graph) -> Graph:
    """The graph without the steps inside containers: a run and a test see a container as one step."""
    return _part(graph, {node.key for node in graph.nodes if node.parent is None})


def _part(graph: Graph, keys: set[str]) -> Graph:
    return Graph(
        tuple(node for node in graph.nodes if node.key in keys),
        tuple(edge for edge in graph.edges if edge.source in keys and edge.target in keys),
    )


def upstream(graph: Graph, key: str) -> set[str]:
    """Every node with a path to `key`, not including `key`. A step inside a container also comes after everything
    before that container."""
    seen: set[str] = set()
    queue = deque([key])
    while queue:
        for edge in graph.incoming(queue.popleft()):
            if edge.source in graph.by_key and edge.source not in seen:
                seen.add(edge.source)
                queue.append(edge.source)
    seen.discard(key)
    node = graph.by_key.get(key)
    if node and node.parent in graph.by_key and node.parent != key and graph.by_key[node.parent].parent is None:
        seen |= upstream(graph, node.parent)
    return seen


def sorted_keys(graph: Graph) -> Sequence[str]:
    """Node keys in an order where every node comes after the nodes before it. Nodes blocked by a cycle are omitted."""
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


def triggers_of(raw: Mapping[str, Any]) -> tuple[RunTrigger, ...]:
    """How runs of a stored graph start. Reads the raw graph, because a draft may not parse."""
    start = next((node for node in raw.get("nodes", []) if node.get("type") == NodeType.START), None)
    if start is None:
        return ()
    settings = start.get("settings") or {}
    kinds = {
        RunTrigger.SCHEDULE: settings.get("schedule"),
        RunTrigger.WEBHOOK: settings.get("webhook"),
        # A form with neither title nor description is still on.
        RunTrigger.FORM: settings.get("form") is not None,
        RunTrigger.SSE: settings.get("sse") is not None,
        RunTrigger.ERROR: settings.get("error_workflow_id"),
    }
    return tuple(kind for kind, on in kinds.items() if on) or (RunTrigger.MANUAL,)
