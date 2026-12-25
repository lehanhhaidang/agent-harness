"""Whether a run that did not succeed may have acted outside, which decides if the items it claimed come back."""

from collections.abc import Callable, Iterable

from domain.workflows.graph import Graph, Node
from domain.workflows.nodes import effect_of
from enums.workflows import Effect, NodeRunStatus, NodeType
from services.workflows.run_contracts import NodeRun, NodeState

OWN_CLAIMS = frozenset({NodeType.REMOVE_DUPLICATES, NodeType.RSS_FEED_READ})
"""Steps whose only writing is the claims themselves."""
NOT_STARTED = {
    NodeType.TOOL: frozenset(
        {"tool_not_found", "tool_needs_chat", "invalid_arguments", "tool_unavailable", "variable_missing"}
    ),
    NodeType.EXECUTE_WORKFLOW: frozenset(
        {"recursive_workflow", "queue_full", "invalid_child_workflow", "variable_missing"}
    ),
}
"""Failures raised before the step reaches anything outside."""


def may_have_acted(graph: Graph, states: Iterable[NodeState], load: Callable[[str], NodeRun | None]) -> bool:
    """True unless it is sure that no writing step did anything. `states` holds the steps of every container pass;
    `load` reads one step's stored result."""
    return any(_acted(graph.by_key.get(state.key.rpartition(":")[2]), state, load) for state in states)


def _acted(node: Node | None, state: NodeState, load: Callable[[str], NodeRun | None]) -> bool:
    if state.status is NodeRunStatus.SKIPPED:
        return False
    if node is None:
        return True
    if node.type in OWN_CLAIMS or effect_of(node) is not Effect.WRITE or _only_answers(node):
        return False
    if node.type in (NodeType.SEND, NodeType.REPLY):
        return _sent(state, load)
    before = NOT_STARTED.get(node.type, frozenset())
    # An earlier attempt may have acted even if the last one could not start.
    return not (state.status is NodeRunStatus.FAILED and state.attempts <= 1 and state.error_code in before)


def _only_answers(node: Node) -> bool:
    """An agent defined in the step without tools has nothing to act with."""
    return node.type is NodeType.AGENT and node.settings.get("mode") == "define" and not node.settings.get("tools")


def _sent(state: NodeState, load: Callable[[str], NodeRun | None]) -> bool:
    """A refused or postponed message was not accepted; the parts sent before it are in `message_ids`."""
    if state.status not in {NodeRunStatus.FAILED, NodeRunStatus.WAITING, NodeRunStatus.STOPPED}:
        return True
    if state.error_code == "delivery_outcome_unknown":
        return True
    stored = load(state.key)
    return stored is None or bool(stored.outputs.get("message_ids"))
