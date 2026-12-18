"""Admin sign-in, refresh, sign-out, and the current admin."""

from uuid import UUID

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel, EmailStr, Field

from controllers.console.admission import AccountDep
from controllers.console.cookies import REFRESH_COOKIE, clear_session_cookies, read_cookie, set_session_cookies
from controllers.console.errors import console_error_response
from extensions.dependencies import ServicesDep
from services.accounts.contracts import PASSWORD_MAX, InvalidSessionError, SessionTokens

router = APIRouter(prefix="/console/api", tags=["auth"])


class SignInRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=PASSWORD_MAX)


class SessionResponse(BaseModel):
    account_id: UUID


class MeResponse(BaseModel):
    account_id: UUID
    workspace_id: UUID
    role: str


def _session_response(response: Response, tokens: SessionTokens, services: ServicesDep) -> SessionResponse:
    set_session_cookies(response, tokens, services.csrf.issue(tokens.account_id), services.console)
    return SessionResponse(account_id=tokens.account_id)


@router.post("/login", response_model=SessionResponse)
def sign_in(body: SignInRequest, response: Response, services: ServicesDep) -> SessionResponse:
    return _session_response(response, services.sessions.sign_in(body.email, body.password), services)


@router.post("/refresh", response_model=SessionResponse)
def refresh(request: Request, response: Response, services: ServicesDep) -> SessionResponse | Response:
    """Exempt from the CSRF header: SameSite=Lax keeps the refresh cookie off cross-site POSTs."""
    token = read_cookie(request, REFRESH_COOKIE, services.console)
    try:
        if not token:
            raise InvalidSessionError
        tokens = services.sessions.refresh(token)
    except InvalidSessionError as error:
        failed = console_error_response(error)
        clear_session_cookies(failed, services.console)
        return failed
    return _session_response(response, tokens, services)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def sign_out(_: AccountDep, request: Request, response: Response, services: ServicesDep) -> None:
    services.sessions.sign_out(read_cookie(request, REFRESH_COOKIE, services.console))
    clear_session_cookies(response, services.console)


@router.get("/me", response_model=MeResponse)
def get_me(caller: AccountDep) -> MeResponse:
    return MeResponse(account_id=caller.account_id, workspace_id=caller.workspace_id, role=caller.role.value)
