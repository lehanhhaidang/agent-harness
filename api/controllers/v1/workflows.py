"""Call workflows with an API key (spec W10-09): the `/v1/workflows` endpoints. MCP is in `controllers/v1/mcp.py`."""

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Query, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from controllers.v1.chat import MAX_EXTERNAL_USER_ID, ApiCallerDep, CredentialsDep, blocking_seconds
from enums.workflows import RunTrigger, WorkflowRunStatus
from extensions.application_services import ApplicationServices
from extensions.dependencies import ServicesDep
from services.api_keys.service import ApiCaller
from services.tools.workflow_api import CallRequest, CallState
from services.workflows.replies import wait_for_reply
from services.workflows.run_contracts import WorkflowRunId

router = APIRouter(prefix="/v1/workflows", tags=["v1"])
MAX_IDEMPOTENCY_KEY = 255


class OfferedWorkflowResponse(BaseModel):
    name: str = Field(description="Names the workflow in the address of a run. It never changes.")
    label: str
    description: str
    inputs: dict[str, Any] = Field(description="JSON Schema of `inputs`.")


class WorkflowCallRequest(BaseModel):
    inputs: dict[str, Any] = Field(default_factory=dict)
    external_user_id: str | None = Field(
        default=None, max_length=MAX_EXTERNAL_USER_ID, description="Server keys only: who the run is for."
    )
    response_mode: Literal["blocking", "async"] = "blocking"


class WorkflowCallErrorResponse(BaseModel):
    code: Literal["workflow_failed", "workflow_stopped"]
    message: str


class WorkflowCallResponse(BaseModel):
    run_id: UUID
    status: WorkflowRunStatus
    outputs: dict[str, Any] = Field(description="What the End step returns; empty until the run succeeded.")
    error: WorkflowCallErrorResponse | None = None


GOES_ON: dict[int | str, dict[str, Any]] = {
    status.HTTP_202_ACCEPTED: {"model": WorkflowCallResponse, "description": "The run goes on. Read it later."}
}


async def finished_or_latest(services: ApplicationServices, api: ApiCaller, run_id: WorkflowRunId) -> CallState:
    """The run once it ended, or as it stands when the blocking timeout is over."""
    seconds = await run_in_threadpool(blocking_seconds, services)
    ended = await wait_for_reply(
        lambda run: services.workflow_api.ended(api, run), services.workflow_replies, run_id, seconds
    )
    return ended or await run_in_threadpool(services.workflow_api.state, api, run_id)


def body_of(state: CallState) -> WorkflowCallResponse:
    error = (
        WorkflowCallErrorResponse.model_validate(dict(zip(("code", "message"), state.error, strict=True)))
        if (state.error)
        else None
    )
    return WorkflowCallResponse(run_id=state.run_id, status=state.status, outputs=dict(state.outputs), error=error)


def _response(state: CallState) -> JSONResponse:
    code = status.HTTP_200_OK if state.ended else status.HTTP_202_ACCEPTED
    return JSONResponse(body_of(state).model_dump(mode="json"), code)


@router.get("", response_model=list[OfferedWorkflowResponse])
def v1_list_workflows(api: ApiCallerDep, services: ServicesDep) -> list[OfferedWorkflowResponse]:
    """The workflows this key can start now."""
    return [
        OfferedWorkflowResponse(name=w.name, label=w.label, description=w.description, inputs=dict(w.inputs))
        for w in services.workflow_api.offered(api)
    ]


@router.post("/{name}/runs", response_model=WorkflowCallResponse, responses=GOES_ON)
async def v1_run_workflow(
    name: str,
    body: WorkflowCallRequest,
    credentials: CredentialsDep,
    services: ServicesDep,
    idempotency_key: Annotated[
        str | None, Header(min_length=1, max_length=MAX_IDEMPOTENCY_KEY, description="Repeats find the same run.")
    ] = None,
) -> JSONResponse:
    """Start a run. `blocking` answers when it ends, `200` also when the workflow failed: read `status`. `202` while
    it goes on. `404 workflow_not_found` when the key's deployment does not list the workflow."""
    api = await run_in_threadpool(
        services.api_admission.admit,
        credentials.secret,
        external_user_id=body.external_user_id,
        user_token=credentials.user_token,
    )
    request = CallRequest(name, body.inputs, RunTrigger.API, idempotency_key)
    run_id = await run_in_threadpool(services.workflow_api.start, api, request)
    if body.response_mode == "async":
        return _response(await run_in_threadpool(services.workflow_api.state, api, run_id))
    return _response(await finished_or_latest(services, api, run_id))


@router.get("/runs/{run_id}", response_model=WorkflowCallResponse, responses=GOES_ON)
async def v1_get_workflow_run(
    run_id: UUID,
    api: ApiCallerDep,
    services: ServicesDep,
    response_mode: Annotated[
        Literal["immediate", "blocking"], Query(description="`blocking` waits up to the blocking timeout.")
    ] = "immediate",
) -> JSONResponse:
    """A run this end user started. `404 workflow_run_not_found` for any other."""
    run = WorkflowRunId(run_id)
    if response_mode == "blocking":
        return _response(await finished_or_latest(services, api, run))
    return _response(await run_in_threadpool(services.workflow_api.state, api, run))
