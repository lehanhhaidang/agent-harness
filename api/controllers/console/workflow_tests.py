"""Admin-only draft execution, private test fixtures and attempt history."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from extensions.dependencies import ServicesDep
from services.workflows.contracts import WorkflowId
from services.workflows.run_contracts import Attempt, Pin, Resolution, UnknownAction, WorkflowRunId
from services.workflows.testing import DraftTest, Plan

router = APIRouter(prefix="/console/api/workflows", tags=["workflows"])


class FixtureBody(BaseModel):
    source_run_id: UUID | None = None
    outputs: dict[str, Any]


class DraftTestStarted(BaseModel):
    run_id: UUID


@router.post("/{workflow_id}/test-plan")
def plan_workflow_test(workflow_id: UUID, body: DraftTest, caller: AdminDep, services: ServicesDep) -> Plan:
    plan, _ = services.workflow_runs.prepare(caller, WorkflowId(workflow_id), body)
    return plan


@router.post("/{workflow_id}/test-run", status_code=status.HTTP_202_ACCEPTED)
def run_workflow_test(workflow_id: UUID, body: DraftTest, caller: AdminDep, services: ServicesDep) -> DraftTestStarted:
    return DraftTestStarted(run_id=services.workflow_runs.test_run(caller, WorkflowId(workflow_id), body))


@router.get("/{workflow_id}/pins")
def list_workflow_pins(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> list[Pin]:
    return services.workflow_runs.pins(caller, WorkflowId(workflow_id))


@router.put("/{workflow_id}/pins/{key}/{handle}", status_code=status.HTTP_204_NO_CONTENT)
def put_workflow_pin(  # noqa: PLR0913 - three path parameters, payload and dependencies
    workflow_id: UUID, key: str, handle: str, body: FixtureBody, caller: AdminDep, services: ServicesDep
) -> None:
    pin = Pin(key, handle, "", body.outputs, services.workflow_runs.clock(), body.source_run_id)
    services.workflow_runs.pin(caller, WorkflowId(workflow_id), pin)


@router.delete("/{workflow_id}/pins/{key}/{handle}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workflow_pin(workflow_id: UUID, key: str, handle: str, caller: AdminDep, services: ServicesDep) -> None:
    services.workflow_runs.unpin(caller, WorkflowId(workflow_id), key, handle)


@router.get("/runs/{run_id}/attempts")
def list_workflow_attempts(run_id: UUID, caller: AdminDep, services: ServicesDep) -> list[Attempt]:
    return services.workflow_runs.attempts(caller, WorkflowRunId(run_id))


class ResolutionBody(BaseModel, str_strip_whitespace=True):
    decision: Resolution
    reason: str = Field(min_length=1)


@router.get("/{workflow_id}/unknown-actions")
def list_unknown_actions(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> list[UnknownAction]:
    return services.workflow_runs.unresolved(caller, WorkflowId(workflow_id))


@router.post("/runs/{run_id}/reconcile/{key}", status_code=status.HTTP_204_NO_CONTENT)
def reconcile_workflow_action(
    run_id: UUID, key: str, body: ResolutionBody, caller: AdminDep, services: ServicesDep
) -> None:
    """Record a checked outcome. This operation never resends a request."""
    services.workflow_runs.reconcile(caller, WorkflowRunId(run_id), key, (body.decision, body.reason))
