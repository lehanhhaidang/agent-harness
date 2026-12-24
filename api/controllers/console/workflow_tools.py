"""Workflows offered to agents as tools (spec W10-02)."""

from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from extensions.dependencies import ServicesDep
from services.tools.workflow_tools import WorkflowToolId, WorkflowToolInput, WorkflowToolRecord
from services.workflows.contracts import WorkflowId

router = APIRouter(prefix="/console/api/workflow-tools", tags=["tools"])


class WorkflowToolInfoBody(BaseModel):
    name: str = Field(min_length=1, max_length=60, description="What people see. A new tool becomes workflow__<name>.")
    description: str = Field(min_length=1, max_length=2000, description="When the model should start this workflow.")


class WorkflowToolBody(WorkflowToolInfoBody):
    workflow_id: UUID = Field(description="The workflow to start. It cannot change later.")


class WorkflowToolResponse(BaseModel):
    id: UUID
    tool_name: str
    name: str
    description: str
    workflow_id: UUID
    workflow_name: str
    ready: bool = Field(description="Whether the workflow is published and on; agents are offered it only then.")


def _response(record: WorkflowToolRecord) -> WorkflowToolResponse:
    return WorkflowToolResponse(
        id=record.id,
        tool_name=record.name,
        name=record.label,
        description=record.description,
        workflow_id=record.workflow_id,
        workflow_name=record.workflow_name,
        ready=record.ready,
    )


@router.get("", response_model=list[WorkflowToolResponse])
def list_workflow_tools(caller: AdminDep, services: ServicesDep) -> list[WorkflowToolResponse]:
    return [_response(r) for r in services.workflow_tools.list_tools(caller)]


@router.post("", response_model=WorkflowToolResponse, status_code=status.HTTP_201_CREATED)
def create_workflow_tool(body: WorkflowToolBody, caller: AdminDep, services: ServicesDep) -> WorkflowToolResponse:
    """`409 workflow_already_tool` when the workflow is offered already."""
    data = WorkflowToolInput(WorkflowId(body.workflow_id), body.name, body.description)
    return _response(services.workflow_tools.create(caller, data))


@router.put("/{tool_id}", response_model=WorkflowToolResponse)
def update_workflow_tool(
    tool_id: UUID, body: WorkflowToolInfoBody, caller: AdminDep, services: ServicesDep
) -> WorkflowToolResponse:
    """The tool's technical name stays, so agents keep it."""
    return _response(services.workflow_tools.update(caller, WorkflowToolId(tool_id), body.name, body.description))


@router.delete("/{tool_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workflow_tool(tool_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    """Agents lose the tool; the workflow stays."""
    services.workflow_tools.delete(caller, WorkflowToolId(tool_id))
