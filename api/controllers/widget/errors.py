"""Translate widget admission errors into HTTP responses with stable error codes."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from services.widget.contracts import (
    AnonymousAccessDeniedError,
    HostAuthNotConfiguredError,
    InvalidHostTokenError,
    InvalidWidgetTokenError,
    NoAllowedRoleError,
    UnknownAppError,
    WidgetError,
)

_STATUS_AND_CODE: dict[type[WidgetError], tuple[int, str]] = {
    UnknownAppError: (status.HTTP_404_NOT_FOUND, "unknown_app"),
    AnonymousAccessDeniedError: (status.HTTP_403_FORBIDDEN, "anonymous_access_denied"),
    HostAuthNotConfiguredError: (status.HTTP_403_FORBIDDEN, "host_auth_not_configured"),
    InvalidHostTokenError: (status.HTTP_401_UNAUTHORIZED, "invalid_host_token"),
    NoAllowedRoleError: (status.HTTP_403_FORBIDDEN, "no_allowed_role"),
    InvalidWidgetTokenError: (status.HTTP_401_UNAUTHORIZED, "invalid_widget_token"),
}


async def _handle_widget_error(_: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, WidgetError):
        raise error
    status_code, code = _STATUS_AND_CODE.get(type(error), (status.HTTP_400_BAD_REQUEST, "bad_request"))
    return JSONResponse(status_code=status_code, content={"code": code, "message": error.message})


def register_widget_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(WidgetError, _handle_widget_error)
