"""Translate API key and `/v1` admission errors into HTTP responses with stable error codes."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from services.api_keys.contracts import (
    ApiKeyLimitReachedError,
    ApiKeyNotFoundError,
    ApiKeysError,
    IdentityModeMismatchError,
    InvalidApiKeyError,
    InvalidApiKeySettingsError,
    InvalidExternalUserIdError,
    InvalidUserTokenError,
    UnknownApiKeyRolesError,
)

_STATUS_AND_CODE: dict[type[Exception], tuple[int, str]] = {
    InvalidApiKeyError: (status.HTTP_401_UNAUTHORIZED, "invalid_api_key"),
    InvalidUserTokenError: (status.HTTP_401_UNAUTHORIZED, "invalid_user_token"),
    ApiKeyNotFoundError: (status.HTTP_404_NOT_FOUND, "api_key_not_found"),
    InvalidApiKeySettingsError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_api_key_settings"),
    UnknownApiKeyRolesError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown_roles"),
    ApiKeyLimitReachedError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "api_key_limit_reached"),
    IdentityModeMismatchError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "identity_mode_mismatch"),
    InvalidExternalUserIdError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_external_user_id"),
}


async def _handle_api_key_error(_: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, ApiKeysError):
        raise error
    status_code, code = _STATUS_AND_CODE.get(type(error), (status.HTTP_400_BAD_REQUEST, "bad_request"))
    # RFC 6750 §3: a 401 for a bearer credential names the scheme.
    headers = {"WWW-Authenticate": "Bearer"} if status_code == status.HTTP_401_UNAUTHORIZED else None
    return JSONResponse(status_code=status_code, content={"code": code, "message": error.message}, headers=headers)


def register_api_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiKeysError, _handle_api_key_error)
