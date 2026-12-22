"""Which nodes of a run come next (spec P4-05, item 11). Pure functions.

Every edge is unknown, taken, or skipped. An edge is taken once its source finished on the edge's handle, and
skipped once its source finished on another handle or was skipped. A node runs once none of its incoming edges is
unknown and at least one is taken; a node whose incoming edges are all skipped is skipped too, and so on downstream.
Nodes that require every input skip when even one incoming branch is skipped.
So after a Condition, a node both branches lead to runs once, after the branch taken.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from domain.workflows.graph import Edge, Graph
from domain.workflows.nodes import REGISTRY


class EdgeState(StrEnum):
    UNKNOWN = "unknown"
    TAKEN = "taken"
    SKIPPED = "skipped"


@dataclass(frozen=True, slots=True)
class Finished:
    """A node that will not run again in this run."""

    handle: str | None
    handles: frozenset[str] = frozenset()
    """The output handle it finished on; None when it was skipped or failed without an error branch."""


@dataclass(frozen=True, slots=True)
class Next:
    ready: tuple[str, ...]
    """Nodes that may run now, in graph order."""
    skipped: tuple[str, ...]
    """Nodes that will never run in this run, newly found."""


def edge_state(edge: Edge, finished: Mapping[str, Finished]) -> EdgeState:
    source = finished.get(edge.source)
    if source is None:
        return EdgeState.UNKNOWN
    active = edge.handle in source.handles if source.handles else source.handle == edge.handle
    return EdgeState.TAKEN if active else EdgeState.SKIPPED


def next_nodes(graph: Graph, finished: Mapping[str, Finished], started: frozenset[str]) -> Next:
    """What to run and what to skip, given the nodes that `finished` and those `started` but not finished."""
    done = dict(finished)
    skipped: list[str] = []
    changed = True
    while changed:
        changed = False
        for node in graph.nodes:
            if node.key in done or node.key in started:
                continue
            states = {edge_state(edge, done) for edge in graph.incoming(node.key)}
            spec = REGISTRY.get((node.type, node.version))
            missing_required = spec and spec.require_all_inputs and EdgeState.SKIPPED in states
            if states == {EdgeState.SKIPPED} or missing_required:
                done[node.key] = Finished(handle=None)
                skipped.append(node.key)
                changed = True
    ready = tuple(
        node.key
        for node in graph.nodes
        if node.key not in done and node.key not in started and _ready(graph, node.key, done)
    )
    return Next(ready=ready, skipped=tuple(skipped))


def _ready(graph: Graph, key: str, done: Mapping[str, Finished]) -> bool:
    states = {edge_state(edge, done) for edge in graph.incoming(key)}
    if not states:
        return True
    return EdgeState.UNKNOWN not in states and EdgeState.TAKEN in states
