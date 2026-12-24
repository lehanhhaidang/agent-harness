"""Public webhook that starts a workflow (spec P4-05, item 4). The secret token in the address is the only key."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from extensions.dependencies import ServicesDep
from services.workflows.replies import wait_for_reply
from services.workflows.run_contracts import Reply

router = APIRouter(prefix="/hooks/workflows", tags=["workflow hooks"])


class HookStartedResponse(BaseModel):
    run_id: UUID


ANSWERS: dict[int | str, dict[str, Any]] = {
    200: {"description": "The workflow's own answer, when it is set to wait. A step may choose another status."},
    504: {"description": "`response_timeout`: the workflow did not answer in time. The run goes on."},
}


@router.post("/{token}", response_model=HookStartedResponse, status_code=status.HTTP_202_ACCEPTED, responses=ANSWERS)
async def start_workflow_from_hook(token: str, request: Request, services: ServicesDep) -> Response:
    """Start a run of the published version with the JSON body as `{{start.body}}`. Answers at once, or with what
    the workflow answers when its Start step says so. `404` for an unknown token or a workflow that is off,
    `422 invalid_body`, `429` past the workflow's rate limit or queue."""
    raw = await request.body()
    call = await run_in_threadpool(services.workflow_runs.webhook, token, raw)
    started = {"run_id": str(call.run_id)}
    if call.wait_seconds is None:
        return JSONResponse(started, status.HTTP_202_ACCEPTED)
    reply = await wait_for_reply(
        services.workflow_runs.webhook_reply, services.workflow_replies, call.run_id, call.wait_seconds
    )
    if reply is None:
        late = {"code": "response_timeout", "message": "The workflow did not answer in time.", **started}
        return JSONResponse(late, status.HTTP_504_GATEWAY_TIMEOUT)
    return _response(reply)


def _response(reply: Reply) -> Response:
    """The type is fixed and browsers may not guess another: the address shares its origin with the Admin UI."""
    headers = {**reply.headers, "X-Content-Type-Options": "nosniff"}
    if reply.respond_with == "empty" or reply.status in {204, 205, 304}:
        return Response(status_code=reply.status, headers=headers)
    if reply.respond_with == "text":
        return PlainTextResponse(reply.body, reply.status, headers)
    return JSONResponse(reply.body, reply.status, headers)
