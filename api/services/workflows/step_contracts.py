"""Shared runner inputs and workspace-scoped dependencies."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid5

from domain.workflows.graph import Graph
from domain.workflows.values import Scope
from enums.workflows import NodeType
from libs.caller import WorkspaceId
from libs.clock import utcnow
from services.workflows.run_contracts import (
    Reply,
    RunLimits,
    WorkflowAgents,
    WorkflowChannels,
    WorkflowChats,
    WorkflowKnowledge,
    WorkflowModels,
    WorkflowRequests,
    WorkflowRunId,
    WorkflowTools,
)

if TYPE_CHECKING:
    from services.workflows.resources import WorkflowResources


@dataclass(frozen=True, slots=True)
class Step:
    """One node, or one item of a For-each, about to run."""

    workspace_id: WorkspaceId
    run_id: WorkflowRunId
    key: str
    """What its results are stored under: the node key; `<container>:<number>:<node>` for a step inside a container;
    `<key>:<index>` for the one step of an old For-each or Loop."""
    kind: NodeType
    settings: Mapping[str, Any]
    scope: Scope
    attempt: int = 1
    earlier: Mapping[str, Any] = field(default_factory=dict)
    """What the node stored while it waited: the chat run or request it waits on."""
    workflow_id: UUID | None = None
    version: int = 1
    linked: bool = False
    graph: Graph | None = None
    ports: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    call: int = 0
    """Which call of the node this is, when one node asks a model or an agent once per row."""
    chat: UUID | None = None
    """The conversation the run came from."""
    is_test: bool = False

    @property
    def node_key(self) -> str:
        """The key in the graph."""
        parts = self.key.split(":")
        return parts[2] if len(parts) > 2 else parts[0]

    @property
    def reserved_id(self) -> UUID:
        """The id of what this step creates outside the run (an agent run, a request). A worker taking over computes
        the same id, so it finds what the dead worker created instead of creating it again."""
        return uuid5(self.run_id, f"{self.key}:{self.attempt}:{self.call}")


@dataclass(frozen=True, slots=True)
class StepTools:
    """What steps call outside the run."""

    models: WorkflowModels
    tools: WorkflowTools
    knowledge: WorkflowKnowledge
    limits: RunLimits
    agents: WorkflowAgents | None = None
    requests: WorkflowRequests | None = None
    clock: Callable[[], datetime] = utcnow
    channels: WorkflowChannels | None = None
    chats: WorkflowChats | None = None
    later: Callable[[WorkflowRunId, float], None] | None = None
    """Queue the run again after a number of seconds, for a send retried later."""

    replies: Callable[[WorkflowRunId, str, Reply], bool] | None = None
    """Stores the answer to the webhook call that started the run; False when another step answered."""
    woken: Callable[[WorkflowRunId], None] | None = None
    """Tells the caller of a waiting webhook to look for its answer."""

    answer_link: Callable[[UUID], str | None] | None = None
    """The public page of a question by its id; None without a public address."""
    resources: "WorkflowResources | None" = None
