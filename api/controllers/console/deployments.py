"""Deployments, their authentication keys, and dry-run token inspection."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Path, status
from pydantic import BaseModel, Field

from controllers.appearance import DeploymentAppearanceSchema
from controllers.console.admission import AccountDep, AdminDep
from enums.channels import (
    ChannelAccessMode,
    ChannelConnectionState,
    ChannelReceiveMode,
    DiscordReplyScope,
)
from enums.deployments import DeploymentKind, KeySource, StandaloneAccessMode, TokenFailureReason
from enums.readiness import ReadinessCheckCode
from extensions.dependencies import ServicesDep
from libs.caller import AppId, ChatCaller, DeploymentId, EndUserCaller
from services.channels.chat import MAX_WELCOME_MESSAGE_LENGTH
from services.channels.contracts import AllowedChannelUser, ChannelDeploymentSettings, ConnectionId
from services.deployments.contracts import (
    ActiveConsoleDeployment,
    ApiDeploymentInput,
    ConsoleDeploymentInput,
    DeploymentPatch,
    DeploymentRecord,
    InvalidDeploymentSettingsError,
    NewChannel,
    RateLimitReport,
    RateLimitValues,
    SigningKeyId,
    SigningKeyRecord,
    StandaloneDeploymentInput,
    TokenHeaderInfo,
    TokenInspectionReport,
)
from services.deployments.service import MAX_LABEL_LENGTH
from services.widget.contracts import WidgetSession

router = APIRouter(prefix="/console/api", tags=["deployments"])


class NewSigningKeyBody(BaseModel):
    label: str = Field(min_length=1, max_length=128)
    public_jwk: dict[str, Any]


class SigningKeyResponse(BaseModel):
    id: UUID
    kid: str
    label: str
    jwk_thumbprint: str
    public_jwk: dict[str, str]
    created_at: datetime


class AllowedChannelUserSchema(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    name: str = Field(default="", max_length=255)
    username: str | None = Field(default=None, max_length=255)


class ChannelDeploymentSettingsResponse(BaseModel):
    receive_mode: ChannelReceiveMode
    access_mode: ChannelAccessMode
    allowed_users: list[AllowedChannelUserSchema]
    welcome_message: str | None
    discord_scope: DiscordReplyScope
    mention_everyone: bool
    show_sources: bool
    connection_state: ChannelConnectionState
    connection_error: str | None


class DeploymentResponse(BaseModel):
    id: UUID
    app_id: UUID
    kind: DeploymentKind
    name: str
    code: str
    enabled: bool
    site_key: str | None
    allowed_origins: list[str]
    anonymous_enabled: bool
    jwt_issuer: str | None
    jwt_audience: str | None
    jwks_url: str | None
    history_enabled: bool
    appearance: DeploymentAppearanceSchema
    signing_keys: list[SigningKeyResponse]
    connection_id: UUID | None = None
    channel: str | None = None
    channel_settings: ChannelDeploymentSettingsResponse | None = None
    created_at: datetime


class VerifyTokenBody(BaseModel):
    token: str = Field(min_length=1, max_length=16_384)


class ConsoleDeploymentBody(BaseModel):
    enabled: bool


class ApiDeploymentBody(BaseModel):
    enabled: bool
    name: str = Field(default="API", min_length=1, max_length=128)
    history_enabled: bool = True


class StandaloneDeploymentBody(BaseModel):
    enabled: bool
    access_mode: StandaloneAccessMode
    appearance: DeploymentAppearanceSchema | None = None
    history_enabled: bool = True


class ActiveConsoleDeploymentResponse(BaseModel):
    id: UUID
    app_id: UUID
    app_name: str
    code: str


class ActiveConsoleResponse(BaseModel):
    deployment: ActiveConsoleDeploymentResponse | None


class ConsoleSessionCallerResponse(BaseModel):
    kind: str
    app_id: UUID
    end_user_id: UUID
    attributes: dict[str, str]


class ConsoleSessionResponse(BaseModel):
    token: str
    expires_in: int
    caller: ConsoleSessionCallerResponse


class TokenHeaderResponse(BaseModel):
    alg: str | None
    kid: str | None


class VerifyTokenResponse(BaseModel):
    valid: bool
    failure_reason: TokenFailureReason | None
    header: TokenHeaderResponse | None
    key_source: KeySource | None
    subject: str | None
    expires_in_seconds: int | None
    issuer_ok: bool | None
    audience_ok: bool | None
    attributes: dict[str, str]


def _signing_key(record: SigningKeyRecord) -> SigningKeyResponse:
    return SigningKeyResponse(
        id=record.id,
        kid=record.kid,
        label=record.label,
        jwk_thumbprint=record.jwk_thumbprint,
        public_jwk=dict(record.public_jwk),
        created_at=record.created_at,
    )


def _channel_settings(settings: ChannelDeploymentSettings | None) -> ChannelDeploymentSettingsResponse | None:
    if settings is None:
        return None
    return ChannelDeploymentSettingsResponse(
        receive_mode=settings.receive_mode,
        access_mode=settings.access_mode,
        allowed_users=[
            AllowedChannelUserSchema(id=u.id, name=u.name, username=u.username) for u in settings.allowed_users
        ],
        welcome_message=settings.welcome_message,
        discord_scope=settings.discord_scope,
        mention_everyone=settings.mention_everyone,
        show_sources=settings.show_sources,
        connection_state=settings.connection_state,
        connection_error=settings.connection_error,
    )


def deployment_response(record: DeploymentRecord) -> DeploymentResponse:
    return DeploymentResponse(
        id=record.id,
        app_id=record.app_id,
        kind=record.kind,
        name=record.name,
        code=record.code,
        enabled=record.enabled,
        site_key=record.site_key,
        allowed_origins=list(record.allowed_origins),
        anonymous_enabled=record.anonymous_enabled,
        jwt_issuer=record.jwt_issuer,
        jwt_audience=record.jwt_audience,
        jwks_url=record.jwks_url,
        history_enabled=record.history_enabled,
        appearance=DeploymentAppearanceSchema.from_domain(record.appearance),
        signing_keys=[_signing_key(key) for key in record.signing_keys],
        connection_id=record.connection_id,
        channel=record.channel,
        channel_settings=_channel_settings(record.channel_settings),
        created_at=record.created_at,
    )


def _header(header: TokenHeaderInfo | None) -> TokenHeaderResponse | None:
    return TokenHeaderResponse(alg=header.alg, kid=header.kid) if header is not None else None


def _report(report: TokenInspectionReport) -> VerifyTokenResponse:
    return VerifyTokenResponse(
        valid=report.valid,
        failure_reason=report.failure_reason,
        header=_header(report.header),
        key_source=report.key_source,
        subject=report.subject,
        expires_in_seconds=report.expires_in_seconds,
        issuer_ok=report.issuer_ok,
        audience_ok=report.audience_ok,
        attributes=dict(report.attributes),
    )


@router.get("/apps/{app_id}/deployments", response_model=list[DeploymentResponse])
def list_app_deployments(app_id: UUID, caller: AdminDep, services: ServicesDep) -> list[DeploymentResponse]:
    return [deployment_response(row) for row in services.deployments.list_by_app(caller, AppId(app_id))]


@router.put("/apps/{app_id}/deployments/console", response_model=DeploymentResponse)
def upsert_console_deployment(
    app_id: UUID,
    body: ConsoleDeploymentBody,
    caller: AdminDep,
    services: ServicesDep,
) -> DeploymentResponse:
    """Create or update the app's Admin UI `console` deployment; enabling it switches off any other."""
    updated = services.deployments.upsert_console(
        caller,
        AppId(app_id),
        ConsoleDeploymentInput(enabled=body.enabled),
    )
    return deployment_response(updated)


@router.get("/deployments/console/active", response_model=ActiveConsoleResponse)
def get_active_console_deployment(caller: AdminDep, services: ServicesDep) -> ActiveConsoleResponse:
    """Return the workspace's active `console` deployment, or null."""
    active: ActiveConsoleDeployment | None = services.deployments.get_active_console(caller)
    if active is None:
        return ActiveConsoleResponse(deployment=None)
    return ActiveConsoleResponse(
        deployment=ActiveConsoleDeploymentResponse(
            id=active.id,
            app_id=active.app_id,
            app_name=active.app_name,
            code=active.code,
        )
    )


@router.post("/deployments/console/session", response_model=ConsoleSessionResponse)
def start_console_session(caller: AdminDep, services: ServicesDep) -> ConsoleSessionResponse:
    """Issue a short-lived chat session with the Setup Agent, bound to the signed-in owner's or admin's account."""
    return _console_session(services.deployments.issue_console_session(caller))


class PlaygroundSessionResponse(ConsoleSessionResponse):
    app_code: str
    """Open the chat page `/chat/{app_code}` with this session."""


@router.post("/apps/{app_id}/playground/session", response_model=PlaygroundSessionResponse)
def start_playground_session(app_id: UUID, caller: AdminDep, services: ServicesDep) -> PlaygroundSessionResponse:
    """Issue a chat session that answers with the app's draft prompt and keeps no history (spec UI-02)."""
    started = services.deployments.issue_playground_session(caller, AppId(app_id))
    session = _console_session(started.session)
    return PlaygroundSessionResponse(**session.model_dump(), app_code=started.code)


@router.put("/apps/{app_id}/deployments/standalone", response_model=DeploymentResponse)
def upsert_standalone_deployment(
    app_id: UUID,
    body: StandaloneDeploymentBody,
    caller: AdminDep,
    services: ServicesDep,
) -> DeploymentResponse:
    """Create or update the app's primary `standalone` chat page (`public` or `private`)."""
    updated = services.deployments.upsert_standalone(
        caller,
        AppId(app_id),
        StandaloneDeploymentInput(
            enabled=body.enabled,
            access_mode=body.access_mode,
            history_enabled=body.history_enabled,
        ),
    )
    return deployment_response(updated)


@router.put("/apps/{app_id}/deployments/api", response_model=DeploymentResponse)
def upsert_api_deployment(
    app_id: UUID, body: ApiDeploymentBody, caller: AdminDep, services: ServicesDep
) -> DeploymentResponse:
    """Create or update the app's primary `api` deployment for the headless `/v1` API."""
    updated = services.deployments.upsert_api(
        caller,
        AppId(app_id),
        ApiDeploymentInput(enabled=body.enabled, name=body.name, history_enabled=body.history_enabled),
    )
    return deployment_response(updated)


@router.post("/deployments/standalone/{code}/session", response_model=ConsoleSessionResponse)
def start_private_standalone_session(
    code: Annotated[str, Path(min_length=1, max_length=64)],
    caller: AccountDep,
    services: ServicesDep,
) -> ConsoleSessionResponse:
    """Issue a short-lived chat session for a `private` standalone page bound to the signed-in account.

    Open to `member` accounts (spec P2-07)."""
    return _console_session(services.deployments.issue_standalone_session(caller, code))


def _console_session(session: WidgetSession) -> ConsoleSessionResponse:
    session_caller: ChatCaller = session.caller
    assert isinstance(session_caller, EndUserCaller)
    return ConsoleSessionResponse(
        token=session.token,
        expires_in=session.expires_in,
        caller=ConsoleSessionCallerResponse(
            kind="user",
            app_id=session_caller.app_id,
            end_user_id=session_caller.end_user_id,
            attributes=dict(session_caller.attributes),
        ),
    )


@router.post(
    "/deployments/{deployment_id}/signing-keys",
    response_model=SigningKeyResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_deployment_signing_key(
    deployment_id: UUID,
    body: NewSigningKeyBody,
    caller: AdminDep,
    services: ServicesDep,
) -> SigningKeyResponse:
    key = services.deployments.add_signing_key(
        caller,
        DeploymentId(deployment_id),
        label=body.label,
        public_jwk=body.public_jwk,
    )
    return _signing_key(key)


@router.delete(
    "/deployments/{deployment_id}/signing-keys/{key_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_deployment_signing_key(
    deployment_id: UUID,
    key_id: UUID,
    caller: AdminDep,
    services: ServicesDep,
) -> None:
    services.deployments.delete_signing_key(caller, DeploymentId(deployment_id), SigningKeyId(key_id))


@router.post("/deployments/{deployment_id}/verify-token", response_model=VerifyTokenResponse)
def verify_deployment_token(
    deployment_id: UUID,
    body: VerifyTokenBody,
    caller: AdminDep,
    services: ServicesDep,
) -> VerifyTokenResponse:
    """Dry-run validate a host JWT in memory without creating end users or issuing sessions."""
    return _report(services.deployments.verify_token(caller, DeploymentId(deployment_id), body.token))


class RateLimitFields(BaseModel):
    messages_per_end_user_per_minute: int | None = None
    messages_per_deployment_per_minute: int | None = None
    max_active_runs: int | None = None
    session_starts_per_ip_per_minute: int | None = None
    messages_per_api_key_per_minute: int | None = None


class RateLimitNumbers(BaseModel):
    messages_per_end_user_per_minute: int
    messages_per_deployment_per_minute: int
    max_active_runs: int
    session_starts_per_ip_per_minute: int
    messages_per_api_key_per_minute: int


class RateLimitsResponse(BaseModel):
    values: RateLimitFields = Field(description="As saved; null means the suggested default, 0 no own limit.")
    ceilings: RateLimitNumbers = Field(description="Operator ceilings; 0 means no ceiling.")
    effective: RateLimitNumbers = Field(description="The limits in force; 0 means unlimited.")


def _rate_limits(report: RateLimitReport) -> RateLimitsResponse:
    return RateLimitsResponse(
        values=RateLimitFields.model_validate(report.values, from_attributes=True),
        ceilings=RateLimitNumbers.model_validate(report.ceilings, from_attributes=True),
        effective=RateLimitNumbers.model_validate(report.effective, from_attributes=True),
    )


@router.get("/deployments/{deployment_id}/rate-limits", response_model=RateLimitsResponse)
def get_rate_limits(deployment_id: UUID, caller: AdminDep, services: ServicesDep) -> RateLimitsResponse:
    """The deployment's saved rate limits, the operator ceilings, and the limits in force."""
    return _rate_limits(services.deployments.get_rate_limits(caller, DeploymentId(deployment_id)))


@router.put("/deployments/{deployment_id}/rate-limits", response_model=RateLimitsResponse)
def set_rate_limits(
    deployment_id: UUID, body: RateLimitFields, caller: AdminDep, services: ServicesDep
) -> RateLimitsResponse:
    """Replace the deployment's rate limits; each must be within the operator ceiling."""
    report = services.deployments.set_rate_limits(
        caller, DeploymentId(deployment_id), RateLimitValues(**body.model_dump())
    )
    return _rate_limits(report)


class ChatPageResponse(BaseModel):
    app_name: str
    deployment_name: str
    code: str


@router.get("/me/chat-pages", response_model=list[ChatPageResponse])
def list_my_chat_pages(caller: AccountDep, services: ServicesDep) -> list[ChatPageResponse]:
    """Private standalone pages the signed-in account may open; the landing page of `member` accounts."""
    return [
        ChatPageResponse(app_name=page.app_name, deployment_name=page.deployment_name, code=page.code)
        for page in services.deployments.list_chat_pages(caller)
    ]


class NewDeploymentBody(BaseModel):
    kind: Literal["widget", "standalone", "api", "channel"]
    name: str = Field(min_length=1, max_length=MAX_LABEL_LENGTH)
    connection_id: UUID | None = None
    receive_mode: ChannelReceiveMode | None = None


class DeploymentPatchBody(BaseModel):
    """Only the sent fields change. Fields that do not belong to the deployment's kind are refused."""

    name: str | None = Field(default=None, min_length=1, max_length=MAX_LABEL_LENGTH)
    enabled: bool | None = None
    history_enabled: bool | None = None
    allowed_origins: list[str] | None = None
    anonymous_enabled: bool | None = None
    jwt_issuer: str | None = Field(default=None, max_length=2048)
    jwt_audience: str | None = Field(default=None, max_length=2048)
    jwks_url: str | None = Field(default=None, max_length=2048)
    access_mode: StandaloneAccessMode | None = None
    appearance: DeploymentAppearanceSchema | None = None
    receive_mode: ChannelReceiveMode | None = None
    channel_access_mode: ChannelAccessMode | None = None
    allowed_users: list[AllowedChannelUserSchema] | None = None
    welcome_message: str | None = Field(default=None, max_length=MAX_WELCOME_MESSAGE_LENGTH)
    discord_scope: DiscordReplyScope | None = None
    mention_everyone: bool | None = None
    show_sources: bool | None = Field(
        default=None, description="Channels: end an answer with the documents it cites, if the agent shows sources."
    )
    connection_id: UUID | None = None


@router.post("/apps/{app_id}/deployments", response_model=DeploymentResponse, status_code=status.HTTP_201_CREATED)
def create_deployment(
    app_id: UUID, body: NewDeploymentBody, caller: AdminDep, services: ServicesDep
) -> DeploymentResponse:
    """Add a widget, standalone, api, or channel deployment to the app."""
    if body.kind == "channel":
        if body.connection_id is None:
            raise InvalidDeploymentSettingsError("Choose a connection for this channel deployment.")
        return deployment_response(
            services.deployments.create_channel(
                caller, AppId(app_id), NewChannel(body.name, ConnectionId(body.connection_id), body.receive_mode)
            )
        )
    return deployment_response(services.deployments.create(caller, AppId(app_id), DeploymentKind(body.kind), body.name))


@router.patch("/deployments/{deployment_id}", response_model=DeploymentResponse)
def update_deployment(
    deployment_id: UUID, body: DeploymentPatchBody, caller: AdminDep, services: ServicesDep
) -> DeploymentResponse:
    """Change the sent settings of a widget, standalone, api, or channel deployment."""
    patch = DeploymentPatch(
        fields=frozenset(body.model_fields_set),
        name=body.name,
        enabled=body.enabled,
        history_enabled=body.history_enabled,
        allowed_origins=tuple(body.allowed_origins) if body.allowed_origins is not None else None,
        anonymous_enabled=body.anonymous_enabled,
        jwt_issuer=body.jwt_issuer,
        jwt_audience=body.jwt_audience,
        jwks_url=body.jwks_url,
        access_mode=body.access_mode,
        appearance=body.appearance.to_domain() if body.appearance is not None else None,
        receive_mode=body.receive_mode,
        channel_access_mode=body.channel_access_mode,
        allowed_users=(
            tuple(AllowedChannelUser(id=u.id, name=u.name, username=u.username) for u in body.allowed_users)
            if body.allowed_users is not None
            else None
        ),
        welcome_message=body.welcome_message,
        discord_scope=body.discord_scope,
        mention_everyone=body.mention_everyone,
        show_sources=body.show_sources,
        connection_id=ConnectionId(body.connection_id) if body.connection_id is not None else None,
    )
    return deployment_response(services.deployments.update(caller, DeploymentId(deployment_id), patch))


@router.post("/deployments/{deployment_id}/site-key", response_model=DeploymentResponse)
def rotate_deployment_site_key(deployment_id: UUID, caller: AdminDep, services: ServicesDep) -> DeploymentResponse:
    """Replace a widget's public site key."""
    return deployment_response(services.deployments.rotate_site_key(caller, DeploymentId(deployment_id)))


@router.delete("/deployments/{deployment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_deployment(deployment_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    """Delete a deployment with its conversations and keys (not the app's first widget)."""
    services.deployments.delete(caller, DeploymentId(deployment_id))


class CheckSubjectResponse(BaseModel):
    kind: Literal["app", "knowledge_base", "deployment", "tool"]
    id: str
    name: str


class ReadinessCheckResponse(BaseModel):
    code: ReadinessCheckCode
    status: Literal["done", "missing", "blocked", "warning"]
    subject: CheckSubjectResponse
    fix: str = Field(description="Admin UI route where the admin fixes it.")


class ReadinessResponse(BaseModel):
    ready: bool = Field(description="False when any check is `missing` or `blocked`.")
    checks: list[ReadinessCheckResponse]


@router.get("/apps/{app_id}/readiness", response_model=ReadinessResponse)
def get_app_readiness(app_id: UUID, caller: AdminDep, services: ServicesDep) -> ReadinessResponse:
    """What still blocks a working chat on the app, check by check."""
    result = services.readiness.check(caller, AppId(app_id))
    return ReadinessResponse(
        ready=result.ready,
        checks=[
            ReadinessCheckResponse(
                code=check.code,
                status=check.status,
                subject=CheckSubjectResponse(kind=check.subject.kind, id=check.subject.id, name=check.subject.name),
                fix=check.fix,
            )
            for check in result.checks
        ],
    )
