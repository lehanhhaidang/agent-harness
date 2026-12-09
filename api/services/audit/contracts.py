"""Records and ports of the audit log (spec P3-07, items 11 and 12)."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, NewType, Protocol
from uuid import UUID

from enums.audit import AuditAction, AuditActor
from libs.caller import AppId, WorkspaceId

AuditEventId = NewType("AuditEventId", UUID)


@dataclass(frozen=True, slots=True)
class NewAuditEvent:
    """Invariant: never holds a secret. Tool settings and credentials are not arguments, and a policy change
    names the changed fields, not their values."""

    workspace_id: WorkspaceId
    actor: AuditActor
    action: AuditAction
    actor_id: str | None = None
    """The account or end user; None for `model` and `system`."""
    app_id: AppId | None = None
    run_id: UUID | None = None
    tool: str | None = None
    arguments: Mapping[str, Any] | None = None
    arguments_hash: str | None = None
    error_code: str | None = None
    details: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class AuditEntry:
    id: AuditEventId
    created_at: datetime
    event: NewAuditEvent


@dataclass(frozen=True, slots=True)
class AuditFilter:
    app_id: AppId | None = None
    run_id: UUID | None = None
    tool: str | None = None
    actor: AuditActor | None = None
    actor_id: str | None = None
    action: AuditAction | None = None
    since: datetime | None = None
    until: datetime | None = None
    before: AuditEventId | None = None
    """Only events older than this one: the last id of the previous page."""


class AuditLog(Protocol):
    def record(self, event: NewAuditEvent) -> None: ...


class AuditReader(Protocol):
    def search(self, workspace_id: WorkspaceId, wanted: AuditFilter, limit: int) -> list[AuditEntry]:
        """Newest first. There is deliberately no method that changes or removes an event."""
        ...
