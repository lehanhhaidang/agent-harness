"""The checks before a workflow is published (spec P4-05, item 10). Pure functions."""

from collections.abc import Iterable

from domain.workflows.chat import chat_problems
from domain.workflows.graph import Edge, Graph, Node, Problem, children, reachable, sorted_keys
from domain.workflows.nodes import REGISTRY, can_disable, handles, is_container, node_problems
from enums.workflows import NodeType

NOT_INSIDE = frozenset({NodeType.START, NodeType.END, NodeType.FOR_EACH, NodeType.LOOP})
"""Steps a container cannot hold: a run's ends, and other containers."""


def publish_problems(graph: Graph) -> list[Problem]:
    """Everything that blocks publishing `graph`, each named by node and setting; empty when it may be published."""
    return [*structure_problems(graph), *node_problems(graph), *chat_problems(graph)]


def structure_problems(graph: Graph) -> list[Problem]:
    """Everything wrong with how the nodes connect (spec P4-05, item 10)."""
    problems: list[Problem] = []
    starts = [node for node in graph.nodes if node.type is NodeType.START]
    if len(starts) != 1:
        problems.append(Problem("one_start_needed"))
    problems.extend(_edge_problems(graph))
    for node in graph.nodes:
        if node.disabled and not can_disable(node):
            problems.append(Problem("cannot_disable", node.key))
        if node.parent and not is_container(graph.by_key.get(node.parent)):
            problems.append(Problem("unknown_container", node.key))
    problems.extend(_container_problems(graph))
    if len(sorted_keys(graph)) != len(graph.nodes):
        problems.append(Problem("cycle"))
    if len(starts) == 1:
        reached = reachable(graph, starts[0].key)
        # With one entry and no cycle, every step inside a container is reached from that entry.
        inside = {node.key for node in graph.nodes if _container_of(graph, node)}
        problems.extend(Problem("unreachable", node.key) for node in graph.nodes if node.key not in reached | inside)
    return problems


def _container_of(graph: Graph, node: Node) -> str | None:
    return node.parent if node.parent and is_container(graph.by_key.get(node.parent)) else None


def _container_problems(graph: Graph) -> Iterable[Problem]:
    for node in graph.nodes:
        if node.parent and node.type in NOT_INSIDE:
            yield Problem("container_depth", node.key)
        if not is_container(node) or node.disabled:
            continue
        inner = children(graph, node.key)
        if not inner.nodes:
            yield Problem("container_empty", node.key)
        elif sum(not inner.incoming(child.key) for child in inner.nodes) != 1:
            yield Problem("container_entry", node.key)


def _pair_problems(graph: Graph) -> Iterable[Problem]:
    for node in graph.nodes:
        spec = REGISTRY.get((node.type, node.version))
        if spec and len(spec.input_ports) > 1:
            for port in spec.input_ports:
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
        if (source.type, source.version) in REGISTRY and edge.handle not in handles(source):
            yield Problem("unknown_handle", source.key, edge.handle)
        if target.type is NodeType.START or edge.source == edge.target:
            yield Problem("invalid_edge", target.key)
        if _container_of(graph, source) != _container_of(graph, target):
            yield Problem("edge_crosses_container", target.key)
        spec = REGISTRY.get((target.type, target.version))
        if spec and spec.input_ports and edge.target_port not in spec.input_ports:
            yield Problem("invalid_target_port", target.key, edge.target_port)
        if edge in seen:
            yield Problem("duplicate_edge", source.key)
        seen.add(edge)
