"""Public webhook that starts a workflow (spec P4-05, item 4). The secret token in the address is the only key."""

from uuid import UUID

from fastapi import APIRouter, Request, status
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from extensions.dependencies import ServicesDep

router = APIRouter(prefix="/hooks/workflows", tags=["workflow hooks"])


class HookStartedResponse(BaseModel):
    run_id: UUID


@router.post("/{token}", response_model=HookStartedResponse, status_code=status.HTTP_202_ACCEPTED)
async def start_workflow_from_hook(token: str, request: Request, services: ServicesDep) -> HookStartedResponse:
    """Start a run of the published version with the JSON body as `{{start.body}}`. `404` for an unknown token or
    a workflow that is off, `422 invalid_body`, `429` past the workflow's rate limit or queue."""
    raw = await request.body()
    run_id = await run_in_threadpool(services.workflow_runs.webhook, token, raw)
    return HookStartedResponse(run_id=run_id)
