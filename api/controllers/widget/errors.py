"""Translate widget admission errors into HTTP responses with stable error codes."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from libs.rate_limits import RateLimitedError, TooManyActiveRunsError
from services.chat.contracts import (
    ChatError,
    ConversationNotFoundError,
    HistoryDisabledError,
    InvalidQuestionError,
    RunNotFoundError,
)
from services.widget.contracts import (
    AnonymousAccessDeniedError,
    HostAuthNotConfiguredError,
    InvalidHostTokenError,
    InvalidWidgetTokenError,
    NoAllowedRoleError,
    OriginNotAllowedError,
    UnknownAppError,
    WidgetError,
)

_STATUS_AND_CODE: dict[type[Exception], tuple[int, str]] = {
    UnknownAppError: (status.HTTP_404_NOT_FOUND, "unknown_app"),
    AnonymousAccessDeniedError: (status.HTTP_403_FORBIDDEN, "anonymous_access_denied"),
    HostAuthNotConfiguredError: (status.HTTP_403_FORBIDDEN, "host_auth_not_configured"),
    OriginNotAllowedError: (status.HTTP_403_FORBIDDEN, "origin_not_allowed"),
    InvalidHostTokenError: (status.HTTP_401_UNAUTHORIZED, "invalid_host_token"),
    NoAllowedRoleError: (status.HTTP_403_FORBIDDEN, "no_allowed_role"),
    InvalidWidgetTokenError: (status.HTTP_401_UNAUTHORIZED, "invalid_widget_token"),
    ConversationNotFoundError: (status.HTTP_404_NOT_FOUND, "conversation_not_found"),
    RunNotFoundError: (status.HTTP_404_NOT_FOUND, "run_not_found"),
    InvalidQuestionError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_question"),
    HistoryDisabledError: (status.HTTP_403_FORBIDDEN, "history_disabled"),
}


async def _handle_widget_error(_: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, WidgetError | ChatError):
        raise error
    status_code, code = _STATUS_AND_CODE.get(type(error), (status.HTTP_400_BAD_REQUEST, "bad_request"))
    return JSONResponse(status_code=status_code, content={"code": code, "message": error.message})


async def _handle_rate_limit(_: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, RateLimitedError | TooManyActiveRunsError):
        raise error
    code = "rate_limited" if isinstance(error, RateLimitedError) else "too_many_active_runs"
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={"code": code, "message": error.message, "retry_after": error.retry_after_seconds},
        headers={"Retry-After": str(error.retry_after_seconds)},
    )


def register_widget_error_handlers(app: FastAPI) -> None:
    for error_type in (WidgetError, ChatError):
        app.add_exception_handler(error_type, _handle_widget_error)
    for error_type in (RateLimitedError, TooManyActiveRunsError):
        app.add_exception_handler(error_type, _handle_rate_limit)
