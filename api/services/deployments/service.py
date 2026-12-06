"""Manage deployment signing keys, role mappings, and dry-run token inspection."""

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from domain.deployments.roles import extract_role_claims, resolve_roles
from enums.deployments import RoleMatchMode, TokenFailureReason
from libs.caller import AdminCaller, AppId, DeploymentId, RoleId
from services.deployments.contracts import (
    AppRoleSummary,
    DeploymentRecord,
    DeploymentStore,
    HostTokenInspector,
    InvalidRoleMappingError,
    InvalidSigningKeyError,
    MatchedRoleInfo,
    RoleMappingInput,
    SignatureVerified,
    SigningKeyId,
    SigningKeyRecord,
    SigningKeyValidator,
    TokenInspectionReport,
)

MAX_LABEL_LENGTH = 128
MAX_EXTERNAL_ROLE_LENGTH = 128
MAX_ROLE_MAPPINGS = 100
TOKEN_LEEWAY_SECONDS = 30
ATTRIBUTE_CLAIMS = ("name", "email")


@dataclass(frozen=True, slots=True)
class DeploymentService:
    """Invariants:
    - Every query and write is scoped to `caller.workspace_id`.
    - `verify_token` runs without opening any write transaction or mutating `end_users`, and returns
      claim/role details only after cryptographic `ES256` signature verification succeeds.
    """

    store: DeploymentStore
    key_validator: SigningKeyValidator
    inspector: HostTokenInspector
    clock: Callable[[], datetime]
    max_signing_keys: int

    def list_by_app(self, caller: AdminCaller, app_id: AppId) -> list[DeploymentRecord]:
        return self.store.list_by_app(caller.workspace_id, app_id)

    def add_signing_key(
        self,
        caller: AdminCaller,
        deployment_id: DeploymentId,
        *,
        label: str,
        public_jwk: Mapping[str, Any],
    ) -> SigningKeyRecord:
        cleaned_label = label.strip()
        if not (0 < len(cleaned_label) <= MAX_LABEL_LENGTH):
            raise InvalidSigningKeyError(f"Give the signing key a label of 1 to {MAX_LABEL_LENGTH} characters.")
        validated = self.key_validator.validate(public_jwk)
        return self.store.add_signing_key(
            caller.workspace_id,
            deployment_id,
            label=cleaned_label,
            key=validated,
            max_keys=self.max_signing_keys,
        )

    def delete_signing_key(self, caller: AdminCaller, deployment_id: DeploymentId, key_id: SigningKeyId) -> None:
        self.store.delete_signing_key(caller.workspace_id, deployment_id, key_id)

    def set_role_mapping(
        self,
        caller: AdminCaller,
        deployment_id: DeploymentId,
        *,
        mode: RoleMatchMode,
        mappings: Sequence[RoleMappingInput],
    ) -> DeploymentRecord:
        normalized = _normalize_mappings(mappings)
        return self.store.set_role_mapping(caller.workspace_id, deployment_id, mode=mode, mappings=normalized)

    def verify_token(self, caller: AdminCaller, deployment_id: DeploymentId, token: str) -> TokenInspectionReport:
        deployment = self.store.get_deployment(caller.workspace_id, deployment_id)
        app_roles = self.store.list_app_roles(caller.workspace_id, deployment.app_id)
        sig = self.inspector.check_signature(
            token,
            signing_keys={key.kid: key.public_jwk for key in deployment.signing_keys},
            jwks_url=deployment.jwks_url,
        )
        if sig.kind == "failed":
            return TokenInspectionReport(
                valid=False,
                failure_reason=sig.reason,
                header=sig.header,
                key_source=sig.key_source,
                subject=None,
                expires_in_seconds=None,
                issuer_ok=None,
                audience_ok=None,
                attributes={},
                raw_roles=(),
                matched_roles=(),
                unmatched_roles=(),
            )
        return _evaluate_claims(sig, deployment, app_roles, self.clock())


def _normalize_mappings(mappings: Sequence[RoleMappingInput]) -> list[RoleMappingInput]:
    if len(mappings) > MAX_ROLE_MAPPINGS:
        raise InvalidRoleMappingError(f"At most {MAX_ROLE_MAPPINGS} role mappings are allowed per deployment.")
    seen: set[str] = set()
    result: list[RoleMappingInput] = []
    for item in mappings:
        ext = item.external_role.strip().lower()
        if not (0 < len(ext) <= MAX_EXTERNAL_ROLE_LENGTH):
            raise InvalidRoleMappingError("External role values must be 1 to 128 characters after trimming.")
        if ext in seen:
            raise InvalidRoleMappingError(f"Duplicate external role mapping: {ext!r}.")
        seen.add(ext)
        result.append(RoleMappingInput(external_role=ext, role_id=item.role_id))
    return result


def _evaluate_claims(
    sig: SignatureVerified,
    deployment: DeploymentRecord,
    app_roles: Sequence[AppRoleSummary],
    now: datetime,
) -> TokenInspectionReport:
    payload = sig.payload
    expires_in, exp_ok = _check_expiry(payload.get("exp"), now.timestamp())
    issuer_ok = deployment.jwt_issuer is None or payload.get("iss") == deployment.jwt_issuer
    audience_ok = _check_audience(payload.get("aud"), deployment.jwt_audience)
    raw_sub = payload.get("sub")
    subject = raw_sub if isinstance(raw_sub, str) and raw_sub else None
    attributes = {name: payload[name] for name in ATTRIBUTE_CLAIMS if isinstance(payload.get(name), str)}

    roles_by_name: dict[str, RoleId] = {role.name: role.id for role in app_roles}
    summary_by_id: dict[RoleId, AppRoleSummary] = {role.id: role for role in app_roles}
    explicit_map: dict[str, RoleId] = {entry.external_role: entry.role_id for entry in deployment.role_mappings}
    raw_roles = extract_role_claims(payload, deployment.roles_claim)
    resolved = resolve_roles(
        raw_roles,
        mode=deployment.role_match_mode,
        app_roles=roles_by_name,
        explicit_mappings=explicit_map,
    )
    matched = tuple(
        MatchedRoleInfo(
            id=role_id,
            name=summary_by_id[role_id].name,
            prompt_published=summary_by_id[role_id].prompt_published,
        )
        for role_id in resolved.role_ids
    )
    reason = _first_claim_failure(
        exp_ok=exp_ok,
        issuer_ok=issuer_ok,
        audience_ok=audience_ok,
        has_subject=subject is not None,
        has_matched_roles=bool(matched),
    )
    return TokenInspectionReport(
        valid=reason is None,
        failure_reason=reason,
        header=sig.header,
        key_source=sig.key_source,
        subject=subject,
        expires_in_seconds=expires_in,
        issuer_ok=issuer_ok,
        audience_ok=audience_ok,
        attributes=attributes,
        raw_roles=raw_roles,
        matched_roles=matched,
        unmatched_roles=resolved.unmatched_roles,
    )


def _check_expiry(raw_exp: Any, now_epoch: float) -> tuple[int | None, bool]:
    if isinstance(raw_exp, bool) or not isinstance(raw_exp, int | float):
        return (None, False)
    remaining = math.floor(float(raw_exp) - now_epoch)
    return (remaining, float(raw_exp) + TOKEN_LEEWAY_SECONDS >= now_epoch)


def _check_audience(raw_aud: Any, expected: str | None) -> bool:
    if expected is None:
        return True
    if isinstance(raw_aud, str):
        return raw_aud == expected
    if isinstance(raw_aud, list) and all(isinstance(item, str) for item in raw_aud):
        return expected in raw_aud
    return False


def _first_claim_failure(
    *,
    exp_ok: bool,
    issuer_ok: bool,
    audience_ok: bool,
    has_subject: bool,
    has_matched_roles: bool,
) -> TokenFailureReason | None:
    checks = (
        (exp_ok, TokenFailureReason.EXPIRED),
        (issuer_ok, TokenFailureReason.WRONG_ISSUER),
        (audience_ok, TokenFailureReason.WRONG_AUDIENCE),
        (has_subject, TokenFailureReason.MISSING_SUBJECT),
        (has_matched_roles, TokenFailureReason.NO_ALLOWED_ROLE),
    )
    for passed, reason in checks:
        if not passed:
            return reason
    return None
