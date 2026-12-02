"""Widget sessions: exchange a host token or the public site key for a short-lived widget token.

The widget sends the returned token as `Authorization: Bearer <token>`. Tokens
are returned in the body, not cookies: the widget runs in a cross-site iframe
where third-party cookies are unreliable.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from extensions.dependencies import ServicesDep
from libs.caller import EndUserCaller, WidgetCaller
from services.widget.contracts import InvalidWidgetTokenError, WidgetSession

router = APIRouter(prefix="/widget/api", tags=["widget"])
bearer = HTTPBearer(auto_error=False)


class HostSessionRequest(BaseModel):
    app_code: str = Field(min_length=1, max_length=64)
    host_token: str = Field(min_length=1, max_length=8192)


class AnonymousSessionRequest(BaseModel):
    app_code: str = Field(min_length=1, max_length=64)
    site_key: str = Field(min_length=1, max_length=64)
    session_id: str = Field(min_length=1, max_length=128)


class CallerResponse(BaseModel):
    kind: str
    app_id: UUID
    end_user_id: UUID
    role: str
    roles: list[str]
    attributes: dict[str, str]


class SessionResponse(BaseModel):
    token: str
    expires_in: int
    caller: CallerResponse


def _caller(caller: WidgetCaller) -> CallerResponse:
    if isinstance(caller, EndUserCaller):
        return CallerResponse(
            kind="user",
            app_id=caller.app_id,
            end_user_id=caller.end_user_id,
            role=caller.role,
            roles=list(caller.roles),
            attributes=dict(caller.attributes),
        )
    return CallerResponse(
        kind="anonymous",
        app_id=caller.app_id,
        end_user_id=caller.end_user_id,
        role=caller.role,
        roles=[caller.role],
        attributes={},
    )


def _session(session: WidgetSession) -> SessionResponse:
    return SessionResponse(token=session.token, expires_in=session.expires_in, caller=_caller(session.caller))


def admit_widget_caller(
    services: ServicesDep, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> WidgetCaller:
    """Raises `InvalidWidgetTokenError` without a valid bearer token."""
    if credentials is None:
        raise InvalidWidgetTokenError
    return services.widget.admit_token(credentials.credentials)


WidgetCallerDep = Annotated[WidgetCaller, Depends(admit_widget_caller)]


@router.post("/session", response_model=SessionResponse)
def start_host_session(body: HostSessionRequest, services: ServicesDep) -> SessionResponse:
    """For visitors signed in on the host site: the host backend signed `host_token` (ES256)."""
    return _session(services.widget.admit_host_user(body.app_code, body.host_token))


@router.post("/session/anonymous", response_model=SessionResponse)
def start_anonymous_session(body: AnonymousSessionRequest, services: ServicesDep) -> SessionResponse:
    """For anonymous visitors, when the app allows it."""
    return _session(services.widget.admit_anonymous(body.app_code, body.site_key, body.session_id))


@router.get("/me", response_model=CallerResponse)
def get_widget_caller(caller: WidgetCallerDep) -> CallerResponse:
    return _caller(caller)
