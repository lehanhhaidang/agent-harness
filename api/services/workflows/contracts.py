"""Records, ports, and errors of the workflows slice (spec P4-05).

Invariants:
- A workflow belongs to one workspace; its name is unique there.
- The draft never runs on a schedule or webhook. Publishing copies it into the next version, numbered from 1 with
  no gap; versions are never changed or deleted while the workflow exists.
- A workflow can be on only once it has a published version.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, NewType, Protocol
from uuid import UUID

from domain.workflows.graph import Problem
from libs.caller import AccountId, WorkspaceId

WorkflowId = NewType("WorkflowId", UUID)
MAX_NAME = 100
MAX_DESCRIPTION = 1_000

# ---------- records ----------


@dataclass(frozen=True, slots=True)
class WorkflowSummary:
    id: WorkflowId
    name: str
    description: str
    enabled: bool
    published_version: int | None
    """The version that triggers run; None until the first publish."""
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class WorkflowRecord:
    summary: WorkflowSummary
    draft: Mapping[str, Any]
    """The draft graph as saved, `{"nodes": [...], "edges": [...]}`."""
    draft_updated_at: datetime


@dataclass(frozen=True, slots=True)
class DraftSaved:
    updated_at: datetime
    problems: tuple[Problem, ...]
    """What would block publishing this draft; saving never waits for them."""


@dataclass(frozen=True, slots=True)
class VersionSummary:
    version: int
    published_by: AccountId | None
    published_at: datetime


@dataclass(frozen=True, slots=True)
class VersionRecord:
    summary: VersionSummary
    graph: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class NewWorkflow:
    name: str
    description: str
    draft: Mapping[str, Any]
    created_by: AccountId


# ---------- ports ----------


class WorkflowStore(Protocol):
    """Workflows of a workspace. Every call is scoped by `workspace_id`; a workflow of another workspace is
    `WorkflowNotFoundError`."""

    def all(self, workspace_id: WorkspaceId) -> list[WorkflowSummary]: ...

    def create(self, workspace_id: WorkspaceId, new: NewWorkflow) -> WorkflowRecord:
        """Raises `WorkflowNameTakenError` (unique constraint on workspace and name)."""
        ...

    def get(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> WorkflowRecord: ...

    def rename(self, workspace_id: WorkspaceId, workflow_id: WorkflowId, name: str, description: str) -> None:
        """Raises `WorkflowNameTakenError` and `WorkflowNotFoundError`."""
        ...

    def save_draft(self, workspace_id: WorkspaceId, workflow_id: WorkflowId, draft: Mapping[str, Any]) -> datetime:
        """Replace the draft; the last save wins. Returns when it was saved."""
        ...

    def publish(
        self, workspace_id: WorkspaceId, workflow_id: WorkflowId, graph: Mapping[str, Any], by: AccountId
    ) -> VersionSummary:
        """Store `graph` as the next version and make it the published one, in one transaction. Two publishes at
        once cannot share a number: the unique constraint on (workflow, version) makes the later one retry."""
        ...

    def versions(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> list[VersionSummary]:
        """Newest first."""
        ...

    def version(self, workspace_id: WorkspaceId, workflow_id: WorkflowId, version: int) -> VersionRecord:
        """Raises `VersionNotFoundError`."""
        ...

    def set_enabled(self, workspace_id: WorkspaceId, workflow_id: WorkflowId, enabled: bool) -> None:
        """Turning on is a conditional write on `published_version IS NOT NULL`; raises `NotPublishedError`."""
        ...

    def delete(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> None:
        """Deletes the workflow with its versions."""
        ...


class WorkflowLimits(Protocol):
    def max_nodes(self, workspace_id: WorkspaceId) -> int: ...


# ---------- errors ----------


class WorkflowsError(Exception):
    """Base error of the workflows slice. `message` is safe to show to the admin."""

    message = "The workflow could not be changed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message


class WorkflowNotFoundError(WorkflowsError):
    message = "This workflow does not exist."


class VersionNotFoundError(WorkflowsError):
    message = "This version does not exist."


class WorkflowNameTakenError(WorkflowsError):
    message = "Another workflow already uses this name."


class InvalidWorkflowNameError(WorkflowsError):
    message = "A workflow needs a name of at most 100 characters, and a description of at most 1,000."


class InvalidGraphError(WorkflowsError):
    """The draft is not a graph (not the shape the canvas saves), so it was not saved."""

    message = "The draft is not a valid workflow graph."

    def __init__(self, reason: str) -> None:
        super().__init__()
        self.reason = reason


class InvalidWorkflowError(WorkflowsError):
    """Publishing found problems; nothing was published."""

    message = "The workflow has problems to fix before it can be published."

    def __init__(self, problems: Sequence[Problem]) -> None:
        super().__init__()
        self.problems = tuple(problems)


class NotPublishedError(WorkflowsError):
    message = "Publish the workflow before turning it on."
