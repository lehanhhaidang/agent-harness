"""Workflow limits of a workspace (spec P4-05, item 14)."""

from libs.caller import WorkspaceId


class CeilingWorkflowLimits:
    """Every workspace gets the operator's ceilings until workspaces can set lower values."""

    def __init__(self, max_nodes: int) -> None:
        self._max_nodes = max_nodes

    def max_nodes(self, workspace_id: WorkspaceId) -> int:  # noqa: ARG002 - same for every workspace for now
        return self._max_nodes
