"""Translate application errors of the console slices into HTTP responses with stable error codes."""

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
from services.providers.contracts import (
    CredentialsNotConfiguredError,
    InvalidCredentialsInputError,
    ProvidersError,
    UnknownProviderError,
)

ConsoleError = AccountsError | ProvidersError

_STATUS_AND_CODE: dict[type[Exception], tuple[int, str]] = {
    SetupAlreadyDoneError: (status.HTTP_409_CONFLICT, "setup_already_done"),
    InitPasswordRequiredError: (status.HTTP_403_FORBIDDEN, "init_password_required"),
    InvalidCredentialsError: (status.HTTP_401_UNAUTHORIZED, "invalid_credentials"),
    LoginLockedError: (status.HTTP_429_TOO_MANY_REQUESTS, "login_locked"),
    InvalidSessionError: (status.HTTP_401_UNAUTHORIZED, "invalid_session"),
    ForbiddenError: (status.HTTP_403_FORBIDDEN, "forbidden"),
    EmailTakenError: (status.HTTP_409_CONFLICT, "email_taken"),
    MemberNotFoundError: (status.HTTP_404_NOT_FOUND, "member_not_found"),
    UnknownProviderError: (status.HTTP_404_NOT_FOUND, "unknown_provider"),
    CredentialsNotConfiguredError: (status.HTTP_404_NOT_FOUND, "credentials_not_configured"),
    InvalidCredentialsInputError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_credentials_input"),
}


def console_error_response(error: ConsoleError) -> JSONResponse:
    status_code, code = _STATUS_AND_CODE.get(type(error), (status.HTTP_400_BAD_REQUEST, "bad_request"))
    return JSONResponse(status_code=status_code, content={"code": code, "message": error.message})


async def _handle_console_error(_: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, AccountsError | ProvidersError):
        raise error
    return console_error_response(error)


def register_console_error_handlers(app: FastAPI) -> None:
    for error_type in (AccountsError, ProvidersError):
        app.add_exception_handler(error_type, _handle_console_error)
