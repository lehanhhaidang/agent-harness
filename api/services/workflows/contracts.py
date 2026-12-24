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
from typing import Any, Literal, NewType, Protocol
from uuid import UUID

from domain.workflows.graph import Problem
from enums.apps import AppUseKind
from enums.workflows import RunTrigger, WorkflowRunStatus
from libs.caller import AccountId, WorkspaceId

WorkflowId = NewType("WorkflowId", UUID)
MAX_NAME = 100
MAX_DESCRIPTION = 1_000

# ---------- records ----------


@dataclass(frozen=True, slots=True)
class LastRun:
    id: UUID
    status: WorkflowRunStatus
    created_at: datetime


@dataclass(frozen=True, slots=True)
class WorkflowSummary:
    id: WorkflowId
    name: str
    description: str
    enabled: bool
    published_version: int | None
    """The version that triggers run; None until the first publish."""
    updated_at: datetime
    next_run_at: datetime | None = None
    """When the schedule runs it next; None when it is off or has no schedule."""
    triggers: tuple[RunTrigger, ...] = ()
    """How runs start, in the published version, or in the draft before the first publish. Empty without a trigger."""
    last_run: LastRun | None = None
    """The newest run that was not a test. Filled only in the list."""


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


@dataclass(frozen=True, slots=True)
class TriggerTarget:
    """A workflow as a schedule, a webhook, or a form starts it."""

    workspace_id: WorkspaceId
    workflow_id: WorkflowId
    enabled: bool
    published_version: int | None
    next_run_at: datetime | None
    name: str = ""


@dataclass(frozen=True, slots=True)
class WorkflowUse:
    kind: AppUseKind
    id: UUID
    name: str


TokenUse = Literal["webhook", "form"]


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

    def save_draft(
        self,
        workspace_id: WorkspaceId,
        workflow_id: WorkflowId,
        draft: Mapping[str, Any],
        expected: datetime | None = None,
    ) -> datetime:
        """Replace the draft; check the revision atomically if supplied. Returns when it was saved."""
        ...

    def publish(
        self,
        workspace_id: WorkspaceId,
        workflow_id: WorkflowId,
        graph: Mapping[str, Any],
        by: AccountId,
        *,
        error_source: WorkflowId | None = None,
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

    def uses(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> tuple["WorkflowUse", ...]:
        """The agents and other workflows that call it. Raises `WorkflowNotFoundError`."""
        ...

    def delete(self, workspace_id: WorkspaceId, workflow_id: WorkflowId) -> None:
        """Deletes the workflow with its versions. Raises `WorkflowNotFoundError` or `WorkflowInUseError`."""
        ...

    def set_next_run(self, workspace_id: WorkspaceId, workflow_id: WorkflowId, at: datetime | None) -> None: ...

    def token(self, workspace_id: WorkspaceId, workflow_id: WorkflowId, use: TokenUse, rotate: bool) -> str:
        """The secret of the workflow's webhook or form address, made on first use; `rotate` replaces it."""
        ...

    def by_token(self, use: TokenUse, token: str) -> "TriggerTarget | None": ...

    def error_handlers(self, workspace_id: WorkspaceId, source: WorkflowId) -> list[TriggerTarget]: ...

    def listening(self) -> list[tuple["TriggerTarget", Mapping[str, Any]]]:
        """Workflows that are on and whose published version, given too, listens to a stream of events."""
        ...

    def due(self, now: datetime, limit: int) -> list["TriggerTarget"]:
        """Workflows that are on and whose next scheduled run is at or before `now`."""
        ...

    def move_next_run(self, workflow_id: WorkflowId, expected: datetime, at: datetime | None) -> bool:
        """Conditional write from `expected`: the worker that moves it owns this firing."""
        ...


class WorkflowLimits(Protocol):
    def max_nodes(self, workspace_id: WorkspaceId) -> int: ...

    def min_schedule_minutes(self, workspace_id: WorkspaceId) -> int:
        """The shortest time allowed between two scheduled runs."""
        ...


class CronSchedules(Protocol):
    def valid(self, cron: str) -> bool: ...

    def next_after(self, cron: str, timezone: str, after: datetime) -> datetime:
        """The first time after `after` the expression matches, in `timezone`. Precondition: `valid(cron)`."""
        ...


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


class WorkflowInUseError(WorkflowsError):
    """Something calls the workflow, so it was not deleted."""

    message = "Something still uses this workflow. Remove it there first."

    def __init__(self, used_by: tuple[WorkflowUse, ...]) -> None:
        super().__init__()
        self.used_by = used_by


class WorkflowOffError(WorkflowsError):
    message = "This workflow is off."


class VersionNotFoundError(WorkflowsError):
    message = "This version does not exist."


class WorkflowNameTakenError(WorkflowsError):
    message = "Another workflow already uses this name."


class InvalidWorkflowNameError(WorkflowsError):
    message = "A workflow needs a name of at most 100 characters, and a description of at most 1,000."


class DraftConflictError(WorkflowsError):
    message = "The draft changed. Reload before saving."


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
