"""Creating, editing, and publishing workflows (spec P4-05, items 1, 2, and 10)."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from domain.workflows.checks import publish_problems
from domain.workflows.graph import Graph, GraphShapeError, Problem, dump, parse, triggers_of
from enums.audit import AuditAction, AuditActor
from enums.workflows import NodeType, RunTrigger
from libs.caller import AdminCaller
from services.audit.contracts import AuditLog, NewAuditEvent
from services.workflows.contracts import (
    MAX_DESCRIPTION,
    MAX_NAME,
    CronSchedules,
    DraftConflictError,
    DraftSaved,
    InvalidGraphError,
    InvalidWorkflowError,
    InvalidWorkflowNameError,
    NewWorkflow,
    TokenUse,
    VersionRecord,
    VersionSummary,
    WorkflowId,
    WorkflowLimits,
    WorkflowNotFoundError,
    WorkflowRecord,
    WorkflowStore,
    WorkflowSummary,
    WorkflowUse,
)

ADDRESS_PATHS: Mapping[TokenUse, str] = {"webhook": "/hooks/workflows", "form": "/f"}
"""Where each public address of a workflow starts; the form's is a page of the web app."""


@dataclass(frozen=True, slots=True)
class PublicAddress:
    path: str
    url: str | None
    """The full address; None while `PUBLIC_URL` is not set."""


STARTER_DRAFT: Mapping[str, Any] = {"version": 1, "nodes": [], "edges": []}
"""A new workflow opens on an empty canvas; the first step the admin adds brings its trigger."""


@dataclass(frozen=True, slots=True)
class WorkflowService:
    """Use cases of workflows. Every caller is an owner or admin, admitted by the transport layer."""

    store: WorkflowStore
    limits: WorkflowLimits
    audit: AuditLog
    schedules: CronSchedules
    clock: Callable[[], datetime]
    public_url: str | None = None

    def all(self, caller: AdminCaller) -> list[WorkflowSummary]:
        return self.store.all(caller.workspace_id)

    def create(self, caller: AdminCaller, name: str, description: str = "") -> WorkflowRecord:
        name, description = _checked_info(name, description)
        new = NewWorkflow(name=name, description=description, draft=STARTER_DRAFT, created_by=caller.account_id)
        return self.store.create(caller.workspace_id, new)

    def get(self, caller: AdminCaller, workflow_id: WorkflowId) -> WorkflowRecord:
        return self.store.get(caller.workspace_id, workflow_id)

    def rename(self, caller: AdminCaller, workflow_id: WorkflowId, name: str, description: str) -> WorkflowRecord:
        name, description = _checked_info(name, description)
        self.store.rename(caller.workspace_id, workflow_id, name, description)
        return self.store.get(caller.workspace_id, workflow_id)

    def save_draft(
        self, caller: AdminCaller, workflow_id: WorkflowId, raw: Any, expected: datetime | None = None
    ) -> DraftSaved:
        """Save the draft as the admin edits. Raises `InvalidGraphError` when `raw` is not a graph; problems that
        only block publishing are returned, so a half-built draft still saves."""
        graph = self._parse(caller, raw)
        self.store.get(caller.workspace_id, workflow_id)
        saved_at = self.store.save_draft(caller.workspace_id, workflow_id, dump(graph), expected)
        return DraftSaved(updated_at=saved_at, problems=tuple(self._problems(caller, graph)))

    def publish(self, caller: AdminCaller, workflow_id: WorkflowId, expected: datetime | None = None) -> VersionSummary:
        """Store the draft as the next version. Raises `InvalidWorkflowError` with every problem found."""
        record = self.store.get(caller.workspace_id, workflow_id)
        if expected is not None and record.draft_updated_at != expected:
            raise DraftConflictError
        graph = self._parse(caller, record.draft)
        problems = self._problems(caller, graph)
        if problems:
            raise InvalidWorkflowError(problems)
        source = self._error_source(caller, workflow_id, graph)
        version = self.store.publish(
            caller.workspace_id, workflow_id, dump(graph), caller.account_id, error_source=source
        )
        if record.summary.enabled:
            self.store.set_next_run(caller.workspace_id, workflow_id, self.next_run(graph))
        self._audit(caller, AuditAction.WORKFLOW_PUBLISHED, workflow_id, version=version.version)
        return version

    def _error_source(self, caller: AdminCaller, workflow_id: WorkflowId, graph: Graph) -> WorkflowId | None:
        start = graph.by_key[start_key_of(graph)]
        raw = start.settings.get("error_workflow_id")
        if raw is None:
            return None
        try:
            source = WorkflowId(UUID(str(raw)))
            starts_otherwise = set(triggers_of(dump(graph))) - {RunTrigger.ERROR}
            if source == workflow_id or starts_otherwise:
                raise ValueError
            self.store.get(caller.workspace_id, source)
        except (ValueError, WorkflowNotFoundError) as error:
            raise InvalidWorkflowError([Problem("setting_invalid", start.key, "error_workflow_id")]) from error
        return source

    def versions(self, caller: AdminCaller, workflow_id: WorkflowId) -> list[VersionSummary]:
        self.store.get(caller.workspace_id, workflow_id)
        return self.store.versions(caller.workspace_id, workflow_id)

    def version(self, caller: AdminCaller, workflow_id: WorkflowId, version: int) -> VersionRecord:
        return self.store.version(caller.workspace_id, workflow_id, version)

    def restore(self, caller: AdminCaller, workflow_id: WorkflowId, version: int) -> WorkflowRecord:
        """Copy a published version back to the draft."""
        record = self.store.version(caller.workspace_id, workflow_id, version)
        self.store.save_draft(caller.workspace_id, workflow_id, record.graph)
        return self.store.get(caller.workspace_id, workflow_id)

    def set_enabled(self, caller: AdminCaller, workflow_id: WorkflowId, enabled: bool) -> WorkflowRecord:
        """Raises `NotPublishedError` when turning on a workflow never published."""
        self.store.set_enabled(caller.workspace_id, workflow_id, enabled)
        next_run = None
        if enabled:
            published = self.store.get(caller.workspace_id, workflow_id).summary.published_version
            version = self.store.version(caller.workspace_id, workflow_id, published or 0)
            next_run = self.next_run(self._parse(caller, version.graph))
        self.store.set_next_run(caller.workspace_id, workflow_id, next_run)
        action = AuditAction.WORKFLOW_TURNED_ON if enabled else AuditAction.WORKFLOW_TURNED_OFF
        self._audit(caller, action, workflow_id)
        return self.store.get(caller.workspace_id, workflow_id)

    def uses(self, caller: AdminCaller, workflow_id: WorkflowId) -> tuple[WorkflowUse, ...]:
        """What stops working when the workflow is turned off, and keeps it from being deleted."""
        return self.store.uses(caller.workspace_id, workflow_id)

    def delete(self, caller: AdminCaller, workflow_id: WorkflowId) -> None:
        """Raises `WorkflowInUseError` while an agent or another workflow calls it."""
        self.store.delete(caller.workspace_id, workflow_id)

    def address(
        self, caller: AdminCaller, workflow_id: WorkflowId, use: TokenUse, rotate: bool = False
    ) -> PublicAddress:
        """The address that starts the workflow; `rotate` cuts off the old one. Made on first use."""
        path = f"{ADDRESS_PATHS[use]}/{self.store.token(caller.workspace_id, workflow_id, use, rotate)}"
        base = (self.public_url or "").rstrip("/")
        return PublicAddress(path=path, url=f"{base}{path}" if base else None)

    def next_run(self, graph: Graph, after: datetime | None = None) -> datetime | None:
        """When the Start node's schedule fires next, or None without a schedule."""
        schedule = start_schedule(graph)
        if schedule is None:
            return None
        return self.schedules.next_after(schedule["cron"], schedule.get("timezone", "UTC"), after or self.clock())

    def _problems(self, caller: AdminCaller, graph: Graph) -> list[Problem]:
        problems = publish_problems(graph)
        schedule = start_schedule(graph)
        if schedule is None or any(p.setting == "schedule" for p in problems):
            return problems
        cron, zone = str(schedule["cron"]), str(schedule.get("timezone", "UTC"))
        if not self.schedules.valid(cron):
            return [*problems, Problem("invalid_cron", start_key_of(graph), "schedule")]
        first = self.schedules.next_after(cron, zone, self.clock())
        second = self.schedules.next_after(cron, zone, first)
        if second - first < timedelta(minutes=self.limits.min_schedule_minutes(caller.workspace_id)):
            return [*problems, Problem("schedule_too_often", start_key_of(graph), "schedule")]
        return problems

    def _parse(self, caller: AdminCaller, raw: Any) -> Graph:
        try:
            return parse(raw, self.limits.max_nodes(caller.workspace_id))
        except GraphShapeError as error:
            raise InvalidGraphError(error.reason) from error

    def _audit(self, caller: AdminCaller, action: AuditAction, workflow_id: WorkflowId, **details: Any) -> None:
        self.audit.record(
            NewAuditEvent(
                workspace_id=caller.workspace_id,
                actor=AuditActor.ACCOUNT,
                actor_id=str(caller.account_id),
                action=action,
                details={"workflow_id": str(workflow_id), **details},
            )
        )


def start_schedule(graph: Graph) -> Mapping[str, Any] | None:
    start = next((node for node in graph.nodes if node.type is NodeType.START), None)
    schedule = start.settings.get("schedule") if start else None
    return schedule if isinstance(schedule, Mapping) and schedule.get("cron") else None


def start_key_of(graph: Graph) -> str:
    return next((node.key for node in graph.nodes if node.type is NodeType.START), "start")


def _checked_info(name: str, description: str) -> tuple[str, str]:
    name, description = name.strip(), description.strip()
    if not name or len(name) > MAX_NAME or len(description) > MAX_DESCRIPTION:
        raise InvalidWorkflowNameError
    return name, description
