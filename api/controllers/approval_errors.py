"""Approval and input request errors as HTTP responses, the same for the Admin API, the widget, and `/v1`."""

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from services.approvals.contracts import (
    AlreadyDecidedError,
    ApprovalError,
    ApprovalNotFoundError,
    InvalidInputError,
    NotApproverError,
)

_STATUS_AND_CODE: dict[type[ApprovalError], tuple[int, str]] = {
    ApprovalNotFoundError: (status.HTTP_404_NOT_FOUND, "approval_not_found"),
    NotApproverError: (status.HTTP_403_FORBIDDEN, "not_approver"),
    AlreadyDecidedError: (status.HTTP_409_CONFLICT, "already_decided"),
    InvalidInputError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_input"),
}


async def _handle_approval_error(_: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, ApprovalError):
        raise error
    status_code, code = _STATUS_AND_CODE.get(type(error), (status.HTTP_400_BAD_REQUEST, "bad_request"))
    content: dict[str, Any] = {"code": code, "message": error.message}
    if isinstance(error, AlreadyDecidedError):
        content |= {"status": error.status.value, "expired": error.expired}
    if isinstance(error, InvalidInputError):
        content |= {"field": error.field, "rule": error.rule}
    return JSONResponse(status_code=status_code, content=content)


async def _handle_invalid_request(_: Request, error: Exception) -> JSONResponse:
    """FastAPI's 422 without the `input` of each error, so an answer's secret value is never sent back.

    Applies to every endpoint: echoing what the client sent adds nothing it does not already have.
    """
    if not isinstance(error, RequestValidationError):
        raise error
    errors = [{k: v for k, v in e.items() if k != "input"} for e in error.errors()]
    return JSONResponse(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, content={"detail": jsonable_encoder(errors)})


def register_approval_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApprovalError, _handle_approval_error)
    app.add_exception_handler(RequestValidationError, _handle_invalid_request)
