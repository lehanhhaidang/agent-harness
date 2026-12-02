"""Session cookies for the Admin UI.

- Access and refresh tokens: `HttpOnly`, `SameSite=Lax`, never readable by scripts.
- CSRF token: readable by the Admin UI, which echoes it in the `X-CSRF-Token` header.
- With `cookie_secure`, cookies are `Secure` and use the `__Host-` prefix (bound to the exact host, path `/`).
"""

from dataclasses import dataclass

from fastapi import Request, Response

from extensions.application_services import ConsoleTransportSettings
from services.accounts.contracts import SessionTokens

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"
HOST_PREFIX = "__Host-"


def cookie_name(base: str, settings: ConsoleTransportSettings) -> str:
    return f"{HOST_PREFIX}{base}" if settings.cookie_secure else base


def read_cookie(request: Request, base: str, settings: ConsoleTransportSettings) -> str | None:
    return request.cookies.get(cookie_name(base, settings))


@dataclass(frozen=True, slots=True)
class _Cookie:
    name: str
    value: str
    max_age: int
    httponly: bool


def set_session_cookies(
    response: Response, tokens: SessionTokens, csrf_token: str, settings: ConsoleTransportSettings
) -> None:
    cookies = (
        _Cookie(cookie_name(ACCESS_COOKIE, settings), tokens.access_token, tokens.access_expires_in, httponly=True),
        _Cookie(cookie_name(REFRESH_COOKIE, settings), tokens.refresh_token, tokens.refresh_expires_in, httponly=True),
        _Cookie(cookie_name(CSRF_COOKIE, settings), csrf_token, tokens.refresh_expires_in, httponly=False),
    )
    for cookie in cookies:
        response.set_cookie(
            cookie.name,
            cookie.value,
            max_age=cookie.max_age,
            httponly=cookie.httponly,
            secure=settings.cookie_secure,
            samesite="lax",
            path="/",
        )


def clear_session_cookies(response: Response, settings: ConsoleTransportSettings) -> None:
    for base in (ACCESS_COOKIE, REFRESH_COOKIE, CSRF_COOKIE):
        response.delete_cookie(cookie_name(base, settings), path="/", secure=settings.cookie_secure, samesite="lax")
