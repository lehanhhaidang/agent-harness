"""The checks before a workflow is published (spec P4-05, item 10). Pure functions."""

from domain.workflows.graph import Graph, Problem, structure_problems
from domain.workflows.nodes import node_problems


def publish_problems(graph: Graph) -> list[Problem]:
    """Everything that blocks publishing `graph`, each named by node and setting; empty when it may be published."""
    return [*structure_problems(graph), *node_problems(graph)]
