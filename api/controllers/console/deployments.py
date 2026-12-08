"""Deployment authentication keys, role mappings, and dry-run token inspection."""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Path, status
from pydantic import BaseModel, Field

from controllers.console.admission import AccountDep, AdminDep
from enums.deployments import DeploymentKind, KeySource, RoleMatchMode, StandaloneAccessMode, TokenFailureReason
from extensions.dependencies import ServicesDep
from libs.caller import AppId, ChatCaller, DeploymentId, EndUserCaller, RoleId
from services.deployments.contracts import (
    ActiveConsoleDeployment,
    ApiDeploymentInput,
    ConsoleDeploymentInput,
    DeploymentRecord,
    MatchedRoleInfo,
    RateLimitReport,
    RateLimitValues,
    RoleMappingEntry,
    RoleMappingInput,
    SigningKeyId,
    SigningKeyRecord,
    StandaloneDeploymentInput,
    TokenHeaderInfo,
    TokenInspectionReport,
)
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


class RoleMappingItemBody(BaseModel):
    external_role: str = Field(min_length=1, max_length=128)
    role_id: UUID


class RoleMappingBody(BaseModel):
    role_match_mode: RoleMatchMode
    mappings: list[RoleMappingItemBody] = Field(default_factory=list, max_length=100)


class RoleMappingEntryResponse(BaseModel):
    external_role: str
    role_id: UUID
    role_name: str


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
    anonymous_role_id: UUID | None
    jwt_issuer: str | None
    jwt_audience: str | None
    jwks_url: str | None
    roles_claim: str
    role_match_mode: RoleMatchMode
    history_enabled: bool
    signing_keys: list[SigningKeyResponse]
    role_mappings: list[RoleMappingEntryResponse]
    created_at: datetime


class VerifyTokenBody(BaseModel):
    token: str = Field(min_length=1, max_length=16_384)


class ConsoleDeploymentBody(BaseModel):
    enabled: bool
    owner_role_id: UUID | None = None
    admin_role_id: UUID | None = None


class ApiDeploymentBody(BaseModel):
    enabled: bool
    name: str = Field(default="API", min_length=1, max_length=128)
    history_enabled: bool = True


class StandaloneDeploymentBody(BaseModel):
    enabled: bool
    access_mode: StandaloneAccessMode
    anonymous_role_id: UUID | None = None
    owner_role_id: UUID | None = None
    admin_role_id: UUID | None = None
    member_role_id: UUID | None = None
    history_enabled: bool = True


class ActiveConsoleDeploymentResponse(BaseModel):
    id: UUID
    app_id: UUID
    app_name: str
    code: str
    role: str


class ActiveConsoleResponse(BaseModel):
    deployment: ActiveConsoleDeploymentResponse | None


class ConsoleSessionCallerResponse(BaseModel):
    kind: str
    app_id: UUID
    end_user_id: UUID
    role: str
    roles: list[str]
    attributes: dict[str, str]


class ConsoleSessionResponse(BaseModel):
    token: str
    expires_in: int
    caller: ConsoleSessionCallerResponse


class TokenHeaderResponse(BaseModel):
    alg: str | None
    kid: str | None


class MatchedRoleResponse(BaseModel):
    id: UUID
    name: str
    prompt_published: bool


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
    raw_roles: list[str]
    matched_roles: list[MatchedRoleResponse]
    unmatched_roles: list[str]


def _signing_key(record: SigningKeyRecord) -> SigningKeyResponse:
    return SigningKeyResponse(
        id=record.id,
        kid=record.kid,
        label=record.label,
        jwk_thumbprint=record.jwk_thumbprint,
        public_jwk=dict(record.public_jwk),
        created_at=record.created_at,
    )


def _role_mapping(entry: RoleMappingEntry) -> RoleMappingEntryResponse:
    return RoleMappingEntryResponse(
        external_role=entry.external_role,
        role_id=entry.role_id,
        role_name=entry.role_name,
    )


def _deployment(record: DeploymentRecord) -> DeploymentResponse:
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
        anonymous_role_id=record.anonymous_role_id,
        jwt_issuer=record.jwt_issuer,
        jwt_audience=record.jwt_audience,
        jwks_url=record.jwks_url,
        roles_claim=record.roles_claim,
        role_match_mode=record.role_match_mode,
        history_enabled=record.history_enabled,
        signing_keys=[_signing_key(key) for key in record.signing_keys],
        role_mappings=[_role_mapping(entry) for entry in record.role_mappings],
        created_at=record.created_at,
    )


def _header(header: TokenHeaderInfo | None) -> TokenHeaderResponse | None:
    return TokenHeaderResponse(alg=header.alg, kid=header.kid) if header is not None else None


def _matched_role(role: MatchedRoleInfo) -> MatchedRoleResponse:
    return MatchedRoleResponse(id=role.id, name=role.name, prompt_published=role.prompt_published)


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
        raw_roles=list(report.raw_roles),
        matched_roles=[_matched_role(role) for role in report.matched_roles],
        unmatched_roles=list(report.unmatched_roles),
    )


@router.get("/apps/{app_id}/deployments", response_model=list[DeploymentResponse])
def list_app_deployments(app_id: UUID, caller: AdminDep, services: ServicesDep) -> list[DeploymentResponse]:
    return [_deployment(row) for row in services.deployments.list_by_app(caller, AppId(app_id))]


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
        ConsoleDeploymentInput(
            enabled=body.enabled,
            owner_role_id=RoleId(body.owner_role_id) if body.owner_role_id else None,
            admin_role_id=RoleId(body.admin_role_id) if body.admin_role_id else None,
        ),
    )
    return _deployment(updated)


@router.get("/deployments/console/active", response_model=ActiveConsoleResponse)
def get_active_console_deployment(caller: AdminDep, services: ServicesDep) -> ActiveConsoleResponse:
    """Return the active `console` deployment visible to the signed-in admin's workspace role, or null."""
    active: ActiveConsoleDeployment | None = services.deployments.get_active_console(caller)
    if active is None:
        return ActiveConsoleResponse(deployment=None)
    return ActiveConsoleResponse(
        deployment=ActiveConsoleDeploymentResponse(
            id=active.id,
            app_id=active.app_id,
            app_name=active.app_name,
            code=active.code,
            role=active.role,
        )
    )


@router.post("/deployments/console/session", response_model=ConsoleSessionResponse)
def start_console_session(caller: AdminDep, services: ServicesDep) -> ConsoleSessionResponse:
    """Issue a short-lived chat session bound to the signed-in admin's account and mapped app role."""
    return _console_session(services.deployments.issue_console_session(caller))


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
            anonymous_role_id=RoleId(body.anonymous_role_id) if body.anonymous_role_id else None,
            owner_role_id=RoleId(body.owner_role_id) if body.owner_role_id else None,
            admin_role_id=RoleId(body.admin_role_id) if body.admin_role_id else None,
            member_role_id=RoleId(body.member_role_id) if body.member_role_id else None,
            history_enabled=body.history_enabled,
        ),
    )
    return _deployment(updated)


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
    return _deployment(updated)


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
            role=session_caller.role,
            roles=list(session_caller.roles),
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


@router.put("/deployments/{deployment_id}/role-mapping", response_model=DeploymentResponse)
def set_deployment_role_mapping(
    deployment_id: UUID,
    body: RoleMappingBody,
    caller: AdminDep,
    services: ServicesDep,
) -> DeploymentResponse:
    updated = services.deployments.set_role_mapping(
        caller,
        DeploymentId(deployment_id),
        mode=body.role_match_mode,
        mappings=[
            RoleMappingInput(external_role=item.external_role, role_id=RoleId(item.role_id)) for item in body.mappings
        ],
    )
    return _deployment(updated)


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
