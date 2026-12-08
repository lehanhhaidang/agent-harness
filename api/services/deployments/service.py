"""Manage deployment signing keys, role mappings, and dry-run token inspection."""

import math
import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from domain.deployments.roles import extract_role_claims, resolve_roles
from enums.accounts import AccountStatus
from enums.deployments import DeploymentKind, RoleMatchMode, StandaloneAccessMode, TokenFailureReason
from libs.caller import AdminCaller, AppId, DeploymentId, EndUserCaller, RoleId
from services.accounts.contracts import AccountStore, InvalidSessionError
from services.deployments.contracts import (
    MAX_RATE_LIMIT_VALUE,
    RATE_LIMIT_FIELDS,
    ActiveConsoleDeployment,
    ApiDeploymentInput,
    AppRoleSummary,
    ChatPage,
    ConsoleDeploymentInput,
    ConsoleRoleNotMappedError,
    DeploymentNotFoundError,
    DeploymentRecord,
    DeploymentStore,
    HostTokenInspector,
    InvalidDeploymentKindError,
    InvalidDeploymentSettingsError,
    InvalidRateLimitsError,
    InvalidRoleMappingError,
    InvalidSigningKeyError,
    LimitAboveCeilingError,
    MatchedRoleInfo,
    RateLimitCeilings,
    RateLimitReport,
    RateLimitValues,
    RoleMappingInput,
    SignatureVerified,
    SigningKeyId,
    SigningKeyRecord,
    SigningKeyValidator,
    StandaloneDeploymentInput,
    StandaloneRoleNotMappedError,
    TokenInspectionReport,
    effective_rate_limits,
)
from services.widget.contracts import WidgetSession, WidgetTokenCodec

CONSOLE_CODE_BYTES = 9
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
    accounts: AccountStore
    key_validator: SigningKeyValidator
    inspector: HostTokenInspector
    widget_tokens: WidgetTokenCodec
    clock: Callable[[], datetime]
    max_signing_keys: int
    widget_token_ttl: int
    rate_limit_ceilings: RateLimitCeilings
    new_token: Callable[[int], str] = secrets.token_urlsafe

    def list_by_app(self, caller: AdminCaller, app_id: AppId) -> list[DeploymentRecord]:
        return self.store.list_by_app(caller.workspace_id, app_id)

    def upsert_console(self, caller: AdminCaller, app_id: AppId, data: ConsoleDeploymentInput) -> DeploymentRecord:
        if data.enabled and data.owner_role_id is None and data.admin_role_id is None:
            raise InvalidRoleMappingError(
                "Assign an app role to at least one workspace role before enabling the console deployment."
            )
        return self.store.upsert_console_deployment(
            caller.workspace_id,
            app_id,
            default_code=self.new_token(CONSOLE_CODE_BYTES),
            data=data,
        )

    def get_active_console(self, caller: AdminCaller) -> ActiveConsoleDeployment | None:
        return self.store.find_active_console(caller.workspace_id, caller.role)

    def upsert_standalone(
        self, caller: AdminCaller, app_id: AppId, data: StandaloneDeploymentInput
    ) -> DeploymentRecord:
        if data.enabled:
            if data.access_mode is StandaloneAccessMode.PUBLIC and data.anonymous_role_id is None:
                raise InvalidRoleMappingError(
                    "Choose an app role for visitors before enabling a public standalone chat page."
                )
            if (
                data.access_mode is StandaloneAccessMode.PRIVATE
                and data.owner_role_id is None
                and data.admin_role_id is None
                and data.member_role_id is None
            ):
                raise InvalidRoleMappingError(
                    "Assign an app role to at least one workspace role before enabling a private standalone page."
                )
        return self.store.upsert_standalone_deployment(
            caller.workspace_id,
            app_id,
            default_code=self.new_token(CONSOLE_CODE_BYTES),
            data=data,
        )

    def list_chat_pages(self, caller: AdminCaller) -> list[ChatPage]:
        """The private standalone pages the caller's workspace role may open (the landing page of members)."""
        return self.store.list_chat_pages(caller.workspace_id, caller.role)

    def upsert_api(self, caller: AdminCaller, app_id: AppId, data: ApiDeploymentInput) -> DeploymentRecord:
        """Raises `InvalidDeploymentSettingsError` for a name outside 1 to 128 characters."""
        name = data.name.strip()
        if not 0 < len(name) <= MAX_LABEL_LENGTH:
            raise InvalidDeploymentSettingsError
        return self.store.upsert_api_deployment(
            caller.workspace_id,
            app_id,
            default_code=self.new_token(CONSOLE_CODE_BYTES),
            data=ApiDeploymentInput(enabled=data.enabled, name=name, history_enabled=data.history_enabled),
        )

    def issue_standalone_session(self, caller: AdminCaller, code: str) -> WidgetSession:
        member = self.accounts.find_membership(caller.account_id, caller.workspace_id)
        if member is None or member.account.status is not AccountStatus.ACTIVE:
            raise InvalidSessionError
        target = self.store.find_standalone_for_account(caller.workspace_id, code, member.role)
        if target is None:
            raise DeploymentNotFoundError
        if target.access_mode is not StandaloneAccessMode.PRIVATE:
            raise InvalidDeploymentKindError
        if target.mapped_role is None or target.mapped_role_id is None:
            raise StandaloneRoleNotMappedError
        end_user_id = self.store.upsert_account_end_user(
            caller.workspace_id, target.app_id, target.id, member.account.id
        )
        session_caller = EndUserCaller(
            workspace_id=caller.workspace_id,
            app_id=target.app_id,
            deployment_id=target.id,
            end_user_id=end_user_id,
            roles=(target.mapped_role,),
            role_ids=(target.mapped_role_id,),
            attributes={
                "id": str(member.account.id),
                "name": member.account.name,
                "email": member.account.email,
            },
        )
        return WidgetSession(
            token=self.widget_tokens.issue(session_caller),
            expires_in=self.widget_token_ttl,
            caller=session_caller,
        )

    def issue_console_session(self, caller: AdminCaller) -> WidgetSession:
        member = self.accounts.find_membership(caller.account_id, caller.workspace_id)
        if member is None or member.account.status is not AccountStatus.ACTIVE:
            raise InvalidSessionError
        active = self.store.find_active_console(caller.workspace_id, member.role)
        if active is None:
            if not self.store.has_enabled_console(caller.workspace_id):
                raise DeploymentNotFoundError
            raise ConsoleRoleNotMappedError
        end_user_id = self.store.upsert_account_end_user(
            caller.workspace_id, active.app_id, active.id, member.account.id
        )
        session_caller = EndUserCaller(
            workspace_id=caller.workspace_id,
            app_id=active.app_id,
            deployment_id=active.id,
            end_user_id=end_user_id,
            roles=(active.role,),
            role_ids=(active.role_id,),
            attributes={
                "id": str(member.account.id),
                "name": member.account.name,
                "email": member.account.email,
            },
        )
        return WidgetSession(
            token=self.widget_tokens.issue(session_caller),
            expires_in=self.widget_token_ttl,
            caller=session_caller,
        )

    def add_signing_key(
        self,
        caller: AdminCaller,
        deployment_id: DeploymentId,
        *,
        label: str,
        public_jwk: Mapping[str, Any],
    ) -> SigningKeyRecord:
        self._require_jwt_deployment(caller, deployment_id)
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
        self._require_jwt_deployment(caller, deployment_id)
        normalized = _normalize_mappings(mappings)
        return self.store.set_role_mapping(caller.workspace_id, deployment_id, mode=mode, mappings=normalized)

    def verify_token(self, caller: AdminCaller, deployment_id: DeploymentId, token: str) -> TokenInspectionReport:
        deployment = self._require_jwt_deployment(caller, deployment_id)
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

    def get_rate_limits(self, caller: AdminCaller, deployment_id: DeploymentId) -> RateLimitReport:
        values = self.store.get_rate_limits(caller.workspace_id, deployment_id)
        return self._rate_limit_report(values)

    def set_rate_limits(
        self, caller: AdminCaller, deployment_id: DeploymentId, values: RateLimitValues
    ) -> RateLimitReport:
        """Raises `InvalidRateLimitsError`, `LimitAboveCeilingError`, or `DeploymentNotFoundError`."""
        for name in RATE_LIMIT_FIELDS:
            value = getattr(values, name)
            if value is None:
                continue
            if not 0 <= value <= MAX_RATE_LIMIT_VALUE:
                raise InvalidRateLimitsError
            ceiling = getattr(self.rate_limit_ceilings, name)
            if ceiling and value > ceiling:
                raise LimitAboveCeilingError(
                    f"{name.replace('_', ' ').capitalize()} may be at most {ceiling} on this install."
                )
        saved = self.store.set_rate_limits(caller.workspace_id, deployment_id, values)
        return self._rate_limit_report(saved)

    def _rate_limit_report(self, values: RateLimitValues) -> RateLimitReport:
        return RateLimitReport(
            values=values,
            ceilings=self.rate_limit_ceilings,
            effective=effective_rate_limits(values, self.rate_limit_ceilings),
        )

    def _require_jwt_deployment(self, caller: AdminCaller, deployment_id: DeploymentId) -> DeploymentRecord:
        deployment = self.store.get_deployment(caller.workspace_id, deployment_id)
        if deployment.kind in {DeploymentKind.CONSOLE, DeploymentKind.STANDALONE}:
            raise InvalidDeploymentKindError
        return deployment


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
