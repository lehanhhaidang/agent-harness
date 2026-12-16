"""Creating, editing, and publishing workflows (spec P4-05, items 1, 2, and 10)."""

from collections.abc import Mapping
from typing import Any

from domain.workflows.checks import publish_problems
from domain.workflows.graph import Graph, GraphShapeError, dump, parse
from enums.audit import AuditAction, AuditActor
from libs.caller import AdminCaller
from services.audit.contracts import AuditLog, NewAuditEvent
from services.workflows.contracts import (
    MAX_DESCRIPTION,
    MAX_NAME,
    DraftSaved,
    InvalidGraphError,
    InvalidWorkflowError,
    InvalidWorkflowNameError,
    NewWorkflow,
    VersionRecord,
    VersionSummary,
    WorkflowId,
    WorkflowLimits,
    WorkflowRecord,
    WorkflowStore,
    WorkflowSummary,
)

STARTER_DRAFT: Mapping[str, Any] = {
    "nodes": [
        {"key": "start", "type": "start", "title": "Start", "position": {"x": 0, "y": 0}, "settings": {}},
        {"key": "end", "type": "end", "title": "End", "position": {"x": 400, "y": 0}, "settings": {"outputs": []}},
    ],
    "edges": [{"source": "start", "handle": "out", "target": "end"}],
}
"""A new workflow opens with a Start node joined to an End node (spec P4-06, item 1)."""


class WorkflowService:
    """Use cases of workflows. Every caller is an owner or admin, admitted by the transport layer."""

    def __init__(self, store: WorkflowStore, limits: WorkflowLimits, audit: AuditLog) -> None:
        self.store = store
        self.limits = limits
        self.audit = audit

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

    def save_draft(self, caller: AdminCaller, workflow_id: WorkflowId, raw: Any) -> DraftSaved:
        """Save the draft as the admin edits. Raises `InvalidGraphError` when `raw` is not a graph; problems that
        only block publishing are returned, so a half-built draft still saves."""
        graph = self._parse(caller, raw)
        self.store.get(caller.workspace_id, workflow_id)
        saved_at = self.store.save_draft(caller.workspace_id, workflow_id, dump(graph))
        return DraftSaved(updated_at=saved_at, problems=tuple(publish_problems(graph)))

    def publish(self, caller: AdminCaller, workflow_id: WorkflowId) -> VersionSummary:
        """Store the draft as the next version. Raises `InvalidWorkflowError` with every problem found."""
        record = self.store.get(caller.workspace_id, workflow_id)
        graph = self._parse(caller, record.draft)
        problems = publish_problems(graph)
        if problems:
            raise InvalidWorkflowError(problems)
        version = self.store.publish(caller.workspace_id, workflow_id, dump(graph), caller.account_id)
        self._audit(caller, AuditAction.WORKFLOW_PUBLISHED, workflow_id, version=version.version)
        return version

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
        action = AuditAction.WORKFLOW_TURNED_ON if enabled else AuditAction.WORKFLOW_TURNED_OFF
        self._audit(caller, action, workflow_id)
        return self.store.get(caller.workspace_id, workflow_id)

    def delete(self, caller: AdminCaller, workflow_id: WorkflowId) -> None:
        self.store.delete(caller.workspace_id, workflow_id)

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


def _checked_info(name: str, description: str) -> tuple[str, str]:
    name, description = name.strip(), description.strip()
    if not name or len(name) > MAX_NAME or len(description) > MAX_DESCRIPTION:
        raise InvalidWorkflowNameError
    return name, description
