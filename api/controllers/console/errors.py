"""Translate accounts errors into HTTP responses with stable error codes."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from services.accounts.contracts import (
    AccountsError,
    EmailTakenError,
    ForbiddenError,
    InitPasswordRequiredError,
    InvalidCredentialsError,
    InvalidSessionError,
    LoginLockedError,
    MemberNotFoundError,
    SetupAlreadyDoneError,
)

_STATUS_AND_CODE: dict[type[AccountsError], tuple[int, str]] = {
    SetupAlreadyDoneError: (status.HTTP_409_CONFLICT, "setup_already_done"),
    InitPasswordRequiredError: (status.HTTP_403_FORBIDDEN, "init_password_required"),
    InvalidCredentialsError: (status.HTTP_401_UNAUTHORIZED, "invalid_credentials"),
    LoginLockedError: (status.HTTP_429_TOO_MANY_REQUESTS, "login_locked"),
    InvalidSessionError: (status.HTTP_401_UNAUTHORIZED, "invalid_session"),
    ForbiddenError: (status.HTTP_403_FORBIDDEN, "forbidden"),
    EmailTakenError: (status.HTTP_409_CONFLICT, "email_taken"),
    MemberNotFoundError: (status.HTTP_404_NOT_FOUND, "member_not_found"),
}


def accounts_error_response(error: AccountsError) -> JSONResponse:
    status_code, code = _STATUS_AND_CODE.get(type(error), (status.HTTP_400_BAD_REQUEST, "bad_request"))
    return JSONResponse(status_code=status_code, content={"code": code, "message": error.message})


async def _handle_accounts_error(_: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, AccountsError):
        raise error
    return accounts_error_response(error)


def register_console_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AccountsError, _handle_accounts_error)
