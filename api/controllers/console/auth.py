"""Admin sign-in, refresh, sign-out, and the current admin."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel, EmailStr, Field, StringConstraints

from controllers.client_ip import ClientIpDep
from controllers.console.admission import AccountDep, AdminDep
from controllers.console.cookies import REFRESH_COOKIE, clear_session_cookies, read_cookie, set_session_cookies
from controllers.console.errors import console_error_response
from extensions.dependencies import ServicesDep
from services.accounts.contracts import PASSWORD_MAX, PASSWORD_MIN, InvalidSessionError, LoginCandidate, SessionTokens
from services.accounts.registration import SignUpInput

router = APIRouter(prefix="/console/api", tags=["auth"])


class SignInRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=PASSWORD_MAX)


class SignUpRequest(BaseModel):
    workspace_name: str = Field(min_length=1, max_length=255)
    name: str = Field(min_length=1, max_length=255)
    email: EmailStr
    password: str = Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)


class SessionResponse(BaseModel):
    account_id: UUID


class MeResponse(BaseModel):
    account_id: UUID
    email: str
    name: str
    workspace_id: UUID
    workspace_name: str
    role: str
    is_system_admin: bool


class RenameRequest(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=PASSWORD_MAX)
    new_password: str = Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)


def _me(member: LoginCandidate) -> MeResponse:
    return MeResponse(
        account_id=member.account.id,
        email=member.account.email,
        name=member.account.name,
        workspace_id=member.workspace_id,
        workspace_name=member.workspace_name,
        role=member.role.value,
        is_system_admin=member.is_system_admin,
    )


def _session_response(response: Response, tokens: SessionTokens, services: ServicesDep) -> SessionResponse:
    set_session_cookies(response, tokens, services.csrf.issue(tokens.account_id), services.console)
    return SessionResponse(account_id=tokens.account_id)


@router.post("/login", response_model=SessionResponse)
def sign_in(body: SignInRequest, response: Response, services: ServicesDep) -> SessionResponse:
    return _session_response(response, services.sessions.sign_in(body.email, body.password), services)


@router.post("/sign-up", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
def sign_up(body: SignUpRequest, response: Response, ip: ClientIpDep, services: ServicesDep) -> SessionResponse:
    """Create an account that owns a new workspace, and sign it in."""
    services.registration.sign_up(
        SignUpInput(workspace_name=body.workspace_name, name=body.name, email=body.email, password=body.password), ip
    )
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
def get_me(caller: AccountDep, services: ServicesDep) -> MeResponse:
    return _me(services.profile.get(caller))


@router.patch("/me", response_model=MeResponse)
def rename_me(body: RenameRequest, caller: AccountDep, services: ServicesDep) -> MeResponse:
    return _me(services.profile.rename(caller, body.name))


@router.post("/me/password", response_model=SessionResponse)
def change_password(
    body: ChangePasswordRequest, response: Response, caller: AccountDep, services: ServicesDep
) -> SessionResponse:
    """Ends every other session of the account; this one continues with new cookies."""
    tokens = services.sessions.change_password(caller, body.current_password, body.new_password)
    return _session_response(response, tokens, services)


@router.patch("/workspace", response_model=MeResponse)
def rename_workspace(body: RenameRequest, caller: AdminDep, services: ServicesDep) -> MeResponse:
    return _me(services.profile.rename_workspace(caller, body.name))
