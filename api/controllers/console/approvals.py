"""The approval inbox and the audit log (spec P3-07, items 3, 11, and 12)."""

import json
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from enums.approvals import ApprovalDecision, ApprovalStatus
from enums.audit import AuditAction, AuditActor
from extensions.dependencies import ServicesDep
from libs.caller import AppId
from libs.csv_export import csv_text
from services.approvals.contracts import ApprovalId, ApprovalView
from services.approvals.service import MAX_LISTED
from services.audit.contracts import AuditEntry, AuditEventId, AuditFilter
from services.audit.service import MAX_PAGE

router = APIRouter(prefix="/console/api", tags=["approvals"])

CSV_COLUMNS = ["time", "actor", "actor_id", "action", "tool", "error_code", "app_id", "run_id", "arguments", "details"]


class CsvResponse(Response):
    media_type = "text/csv; charset=utf-8"


class TurnResponse(BaseModel):
    query: str
    answer: str


class ApprovalResponse(BaseModel):
    id: UUID
    status: ApprovalStatus
    app_id: UUID
    app_name: str
    tool: str
    label: str | None = Field(description="What the admin calls the tool, if set.")
    descriptions: dict[str, str] = Field(description="What the arguments mean, by dotted path.")
    arguments: dict[str, Any] = Field(description="Exactly what the tool receives when the call is approved.")
    run_id: UUID
    user_name: str | None = Field(description="The verified `name` claim, when the host sends one.")
    user_subject: str
    created_at: datetime
    expires_at: datetime
    decided_by: str | None = Field(description="`account:<id>`, `end_user:<id>`, or `system:timeout`.")
    decided_at: datetime | None
    reason: str | None
    recent: list[TurnResponse] = Field(description="The conversation's last turns, oldest first.")


class ApprovalListResponse(BaseModel):
    approvals: list[ApprovalResponse]
    pending: int = Field(description="Requests that wait for an admin in the whole workspace.")


class DecisionRequest(BaseModel):
    decision: ApprovalDecision
    reason: str | None = Field(default=None, max_length=500, description="Told to the model when rejecting.")


class DecisionResponse(BaseModel):
    id: UUID
    status: ApprovalStatus


class AuditEventResponse(BaseModel):
    id: UUID
    created_at: datetime
    actor: AuditActor
    actor_id: str | None
    action: AuditAction
    app_id: UUID | None
    run_id: UUID | None
    tool: str | None
    arguments: dict[str, Any] | None
    arguments_hash: str | None
    error_code: str | None
    details: dict[str, Any]


class AuditFilterQuery(BaseModel):
    app_id: UUID | None = None
    run_id: UUID | None = None
    tool: str | None = None
    actor: AuditActor | None = None
    actor_id: str | None = None
    action: AuditAction | None = None
    since: datetime | None = None
    until: datetime | None = None


class AuditQuery(AuditFilterQuery):
    before: UUID | None = Field(default=None, description="The last id of the previous page.")
    limit: int = Field(default=50, ge=1, le=MAX_PAGE)


def _approval(view: ApprovalView) -> ApprovalResponse:
    request = view.request
    return ApprovalResponse(
        id=request.id,
        status=request.status,
        app_id=request.app_id,
        app_name=view.app_name,
        tool=request.tool,
        label=request.label,
        descriptions=dict(request.descriptions),
        arguments=dict(request.arguments),
        run_id=request.run_id,
        user_name=view.user_name,
        user_subject=view.user_subject,
        created_at=request.created_at,
        expires_at=request.expires_at,
        decided_by=request.decided_by,
        decided_at=request.decided_at,
        reason=request.reason,
        recent=[TurnResponse(query=t.query, answer=t.answer) for t in view.recent],
    )


def _event(entry: AuditEntry) -> AuditEventResponse:
    event = entry.event
    return AuditEventResponse(
        id=entry.id,
        created_at=entry.created_at,
        actor=event.actor,
        actor_id=event.actor_id,
        action=event.action,
        app_id=event.app_id,
        run_id=event.run_id,
        tool=event.tool,
        arguments=None if event.arguments is None else dict(event.arguments),
        arguments_hash=event.arguments_hash,
        error_code=event.error_code,
        details=dict(event.details),
    )


@router.get("/approvals", response_model=ApprovalListResponse)
def list_approvals(
    caller: AdminDep,
    services: ServicesDep,
    status: Literal["pending", "decided"] = "pending",
    limit: Annotated[int, Query(ge=1, le=MAX_LISTED)] = 50,
) -> ApprovalListResponse:
    """Requests that admins decide. Those the end user confirms are not listed here."""
    found = services.approvals.inbox(caller, decided=status == "decided", limit=limit)
    return ApprovalListResponse(approvals=[_approval(v) for v in found], pending=services.approvals.count_open(caller))


@router.post("/approvals/{request_id}/decision", response_model=DecisionResponse)
def decide_approval(
    request_id: UUID, body: DecisionRequest, caller: AdminDep, services: ServicesDep
) -> DecisionResponse:
    """The run continues once all its requests are decided. `409 already_decided` carries the outcome that won."""
    decided = services.approvals.decide(caller, ApprovalId(request_id), body.decision, body.reason)
    return DecisionResponse(id=decided.id, status=decided.status)


def _filter(query: AuditFilterQuery, before: UUID | None = None) -> AuditFilter:
    return AuditFilter(
        app_id=AppId(query.app_id) if query.app_id else None,
        run_id=query.run_id,
        tool=query.tool,
        actor=query.actor,
        actor_id=query.actor_id,
        action=query.action,
        since=query.since,
        until=query.until,
        before=AuditEventId(before) if before else None,
    )


@router.get("/audit-events", response_model=list[AuditEventResponse])
def list_audit_events(
    caller: AdminDep, services: ServicesDep, query: Annotated[AuditQuery, Query()]
) -> list[AuditEventResponse]:
    """Newest first. Events cannot be changed or deleted."""
    wanted = _filter(query, query.before)
    return [_event(entry) for entry in services.audit.search(caller, wanted, query.limit)]


@router.get("/audit-events/export", response_class=CsvResponse)
def export_audit_events(
    caller: AdminDep, services: ServicesDep, query: Annotated[AuditFilterQuery, Query()]
) -> CsvResponse:
    """The newest 10,000 matching events as CSV."""
    rows = [_csv_row(entry) for entry in services.audit.export(caller, _filter(query))]
    headers = {"Content-Disposition": 'attachment; filename="audit-log.csv"'}
    return CsvResponse(csv_text(CSV_COLUMNS, rows), headers=headers)


def _csv_row(entry: AuditEntry) -> list[str]:
    event = entry.event
    arguments = "" if event.arguments is None else json.dumps(event.arguments, ensure_ascii=False)
    details = json.dumps(event.details, ensure_ascii=False) if event.details else ""
    ids = [str(value or "") for value in (event.app_id, event.run_id)]
    actor = [event.actor.value, event.actor_id or ""]
    return [
        entry.created_at.isoformat(),
        *actor,
        event.action.value,
        event.tool or "",
        event.error_code or "",
        *ids,
        arguments,
        details,
    ]
