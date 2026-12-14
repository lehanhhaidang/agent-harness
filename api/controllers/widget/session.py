"""Widget sessions: exchange a host token or the public site key for a short-lived widget token.

The widget sends the returned token as `Authorization: Bearer <token>`. Tokens
are returned in the body, not cookies: the widget runs in a cross-site iframe
where third-party cookies are unreliable.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from controllers.appearance import DeploymentAppearanceSchema
from controllers.widget.client_ip import ClientIpDep
from enums.deployments import StandaloneAccessMode
from extensions.dependencies import ServicesDep
from libs.caller import ChatCaller, EndUserCaller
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
    origin: str = Field(
        min_length=1, max_length=2048, description="The host page's origin, as the browser reported it to the widget."
    )


class EmbedSettingsResponse(BaseModel):
    allowed_origins: list[str]
    allow_same_origin: bool = False
    anonymous_enabled: bool
    host_sign_in: bool
    console_sign_in: bool = False
    history_enabled: bool = True
    appearance: DeploymentAppearanceSchema = Field(default_factory=DeploymentAppearanceSchema)


class StandaloneSettingsResponse(BaseModel):
    app_name: str
    deployment_name: str
    access_mode: StandaloneAccessMode
    history_enabled: bool
    appearance: DeploymentAppearanceSchema = Field(default_factory=DeploymentAppearanceSchema)


class StandaloneSessionRequest(BaseModel):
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


def _caller(caller: ChatCaller) -> CallerResponse:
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
) -> ChatCaller:
    """Raises `InvalidWidgetTokenError` without a valid bearer token."""
    if credentials is None:
        raise InvalidWidgetTokenError
    return services.widget.admit_token(credentials.credentials)


WidgetCallerDep = Annotated[ChatCaller, Depends(admit_widget_caller)]


@router.post("/session", response_model=SessionResponse)
def start_host_session(body: HostSessionRequest, services: ServicesDep, ip: ClientIpDep) -> SessionResponse:
    """For visitors signed in on the host site: the host backend signed `host_token` (ES256)."""
    return _session(services.widget.admit_host_user(body.app_code, body.host_token, client_ip=ip))


@router.post("/session/anonymous", response_model=SessionResponse)
def start_anonymous_session(body: AnonymousSessionRequest, services: ServicesDep, ip: ClientIpDep) -> SessionResponse:
    """For anonymous visitors, when the app allows it."""
    return _session(
        services.widget.admit_anonymous(body.app_code, body.site_key, body.session_id, body.origin, client_ip=ip)
    )


@router.get("/apps/{app_code}", response_model=EmbedSettingsResponse)
def get_embed_settings(
    app_code: Annotated[str, Path(min_length=1, max_length=64)], services: ServicesDep
) -> EmbedSettingsResponse:
    """Public: which host pages may embed the app and which sign-in paths it offers."""
    settings = services.widget.embed_settings(app_code)
    return EmbedSettingsResponse(
        allowed_origins=list(settings.allowed_origins),
        allow_same_origin=settings.allow_same_origin,
        anonymous_enabled=settings.anonymous_enabled,
        host_sign_in=settings.host_sign_in,
        console_sign_in=settings.console_sign_in,
        history_enabled=settings.history_enabled,
        appearance=DeploymentAppearanceSchema.from_domain(settings.appearance),
    )


@router.get("/standalone/{code}", response_model=StandaloneSettingsResponse)
def get_standalone_settings(
    code: Annotated[str, Path(min_length=1, max_length=64)], services: ServicesDep
) -> StandaloneSettingsResponse:
    """Public metadata for `/s/{code}`: app title, access mode (`public` vs `private`), and history flag."""
    settings = services.widget.standalone_settings(code)
    return StandaloneSettingsResponse(
        app_name=settings.app_name,
        deployment_name=settings.deployment_name,
        access_mode=settings.access_mode,
        history_enabled=settings.history_enabled,
        appearance=DeploymentAppearanceSchema.from_domain(settings.appearance),
    )


@router.post("/standalone/{code}/session", response_model=SessionResponse)
def start_public_standalone_session(
    code: Annotated[str, Path(min_length=1, max_length=64)],
    body: StandaloneSessionRequest,
    services: ServicesDep,
    ip: ClientIpDep,
) -> SessionResponse:
    """Issue a visitor session for a `public` standalone deployment."""
    return _session(services.widget.admit_standalone_public(code, body.session_id, client_ip=ip))


@router.get("/me", response_model=CallerResponse)
def get_widget_caller(caller: WidgetCallerDep) -> CallerResponse:
    return _caller(caller)
