"""What workflows ask owners and admins, as the Approvals inbox shows it (spec P4-05, item 9; P4-06, item 8)."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from libs.caller import WorkspaceId
from services.workflows.contracts import WorkflowsError
from services.workflows.run_contracts import WorkflowRunId


@dataclass(frozen=True, slots=True)
class OpenRequest:
    id: UUID
    workflow_id: UUID
    workflow_name: str
    run_id: WorkflowRunId
    node_key: str
    kind: str
    message: str
    details: Mapping[str, Any]
    status: str
    created_at: datetime
    expires_at: datetime


class RequestInbox(Protocol):
    def open(self, workspace_id: WorkspaceId) -> list[OpenRequest]: ...

    def get(self, workspace_id: WorkspaceId, request_id: UUID) -> OpenRequest:
        """Raises `RequestNotFoundError`."""
        ...

    def decide(
        self, workspace_id: WorkspaceId, request_id: UUID, status: str, answer: Mapping[str, Any] | None, by: str
    ) -> None:
        """Raises `AlreadyDecidedError`."""
        ...

    def expire_due(self, now: datetime) -> list[UUID]: ...


class RequestNotFoundError(WorkflowsError):
    message = "This request does not exist."


class AlreadyDecidedError(WorkflowsError):
    message = "This request was already answered."


class InvalidAnswerError(WorkflowsError):
    message = "The answer does not fit the question."
