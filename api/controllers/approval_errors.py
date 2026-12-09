"""Approval errors as HTTP responses, the same for the Admin API, the widget, and `/v1`."""

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from services.approvals.contracts import (
    AlreadyDecidedError,
    ApprovalError,
    ApprovalNotFoundError,
    NotApproverError,
)

_STATUS_AND_CODE: dict[type[ApprovalError], tuple[int, str]] = {
    ApprovalNotFoundError: (status.HTTP_404_NOT_FOUND, "approval_not_found"),
    NotApproverError: (status.HTTP_403_FORBIDDEN, "not_approver"),
    AlreadyDecidedError: (status.HTTP_409_CONFLICT, "already_decided"),
}


async def _handle_approval_error(_: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, ApprovalError):
        raise error
    status_code, code = _STATUS_AND_CODE.get(type(error), (status.HTTP_400_BAD_REQUEST, "bad_request"))
    content: dict[str, Any] = {"code": code, "message": error.message}
    if isinstance(error, AlreadyDecidedError):
        content |= {"status": error.status.value, "expired": error.expired}
    return JSONResponse(status_code=status_code, content=content)


def register_approval_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApprovalError, _handle_approval_error)
