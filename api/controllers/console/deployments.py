"""Deployment authentication keys, role mappings, and dry-run token inspection."""

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from enums.deployments import DeploymentKind, KeySource, RoleMatchMode, TokenFailureReason
from extensions.dependencies import ServicesDep
from libs.caller import AppId, DeploymentId, RoleId
from services.deployments.contracts import (
    DeploymentRecord,
    MatchedRoleInfo,
    RoleMappingEntry,
    RoleMappingInput,
    SigningKeyId,
    SigningKeyRecord,
    TokenHeaderInfo,
    TokenInspectionReport,
)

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
    signing_keys: list[SigningKeyResponse]
    role_mappings: list[RoleMappingEntryResponse]
    created_at: datetime


class VerifyTokenBody(BaseModel):
    token: str = Field(min_length=1, max_length=16_384)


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
