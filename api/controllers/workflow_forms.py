"""Public form that starts a workflow. The secret token in the address is the only key, as for a webhook."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from extensions.dependencies import ServicesDep

router = APIRouter(prefix="/workflow-forms", tags=["workflow forms"])


class WorkflowFormResponse(BaseModel):
    title: str
    description: str
    fields: dict[str, Any] = Field(description="The form's fields, as a JSON Schema object.")


class WorkflowFormSubmission(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    submission_id: UUID = Field(description="Chosen by the page once per filled form: sending it twice starts one run.")


class WorkflowFormSentResponse(BaseModel):
    run_id: UUID


@router.get("/{token}", response_model=WorkflowFormResponse)
def get_workflow_form(token: str, services: ServicesDep) -> WorkflowFormResponse:
    """What the published form asks. `404` for an unknown token or a workflow that is off."""
    form = services.workflow_runs.form(token)
    return WorkflowFormResponse(title=form.title, description=form.description, fields=dict(form.fields))


@router.post("/{token}", response_model=WorkflowFormSentResponse, status_code=status.HTTP_202_ACCEPTED)
def submit_workflow_form(token: str, body: WorkflowFormSubmission, services: ServicesDep) -> WorkflowFormSentResponse:
    """Start a run with the answers as `{{start.inputs.…}}`. `404` as for reading the form, `422 invalid_inputs`,
    `429` past the workflow's rate limit or queue."""
    return WorkflowFormSentResponse(run_id=services.workflow_runs.submit_form(token, body.values, body.submission_id))
