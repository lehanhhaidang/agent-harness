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
from services.apps.contracts import (
    AppNameTakenError,
    AppNotFoundError,
    AppsError,
    EmptyPromptError,
    InvalidAppSettingsError,
    PromptConflictError,
    PromptVersionNotFoundError,
    RoleInUseError,
    RoleNameTakenError,
    RoleNotFoundError,
)
from services.providers.contracts import (
    CredentialsNotConfiguredError,
    InvalidCredentialsInputError,
    ProvidersError,
    UnknownProviderError,
)

ConsoleError = AccountsError | ProvidersError | AppsError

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
    AppNotFoundError: (status.HTTP_404_NOT_FOUND, "app_not_found"),
    RoleNotFoundError: (status.HTTP_404_NOT_FOUND, "role_not_found"),
    PromptVersionNotFoundError: (status.HTTP_404_NOT_FOUND, "prompt_version_not_found"),
    AppNameTakenError: (status.HTTP_409_CONFLICT, "app_name_taken"),
    RoleNameTakenError: (status.HTTP_409_CONFLICT, "role_name_taken"),
    RoleInUseError: (status.HTTP_409_CONFLICT, "role_in_use"),
    InvalidAppSettingsError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_app_settings"),
    EmptyPromptError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "empty_prompt"),
    PromptConflictError: (status.HTTP_409_CONFLICT, "prompt_conflict"),
}


def console_error_response(error: ConsoleError) -> JSONResponse:
    status_code, code = _STATUS_AND_CODE.get(type(error), (status.HTTP_400_BAD_REQUEST, "bad_request"))
    return JSONResponse(status_code=status_code, content={"code": code, "message": error.message})


async def _handle_console_error(_: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, AccountsError | ProvidersError | AppsError):
        raise error
    return console_error_response(error)


def register_console_error_handlers(app: FastAPI) -> None:
    for error_type in (AccountsError, ProvidersError, AppsError):
        app.add_exception_handler(error_type, _handle_console_error)
