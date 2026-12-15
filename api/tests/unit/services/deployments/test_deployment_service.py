"""Unit tests for `DeploymentService`, including single-pass dry-run token inspection."""

import json
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

from adapters.auth.host_tokens import CompositeHostTokenVerifier
from adapters.auth.signing_keys import PyJwkSigningKeyValidator
from adapters.auth.widget_tokens import JwtWidgetTokenCodec
from enums.accounts import WorkspaceRole
from enums.deployments import DeploymentKind, KeySource, RoleMatchMode, StandaloneAccessMode, TokenFailureReason
from libs.caller import AccountId, AdminCaller, AppId, DeploymentId, EndUserId, RoleId, WorkspaceId
from services.accounts.contracts import NewAccount
from services.apps.contracts import RoleNotFoundError
from services.deployments.contracts import (
    ActiveConsoleDeployment,
    ApiDeploymentInput,
    AppRoleSummary,
    ChatPage,
    ConsoleDeploymentInput,
    ConsoleReservedError,
    ConsoleRoleNotMappedError,
    DeploymentRecord,
    InvalidDeploymentKindError,
    InvalidRateLimitsError,
    InvalidRoleMappingError,
    LimitAboveCeilingError,
    NewDeployment,
    PlaygroundTarget,
    PrivateStandaloneTarget,
    RateLimitCeilings,
    RateLimitValues,
    RoleMappingEntry,
    RoleMappingInput,
    SigningKeyId,
    SigningKeyRecord,
    StandaloneDeploymentInput,
    StandaloneRoleNotMappedError,
    ValidatedSigningKey,
    WidgetSettingsInput,
)
from services.deployments.service import DeploymentService
from tests.fakes.accounts import InMemoryAccounts

NOW = datetime(2026, 12, 6, 15, 0, 0, tzinfo=UTC)
CALLER = AdminCaller(
    account_id=AccountId(uuid4()),
    workspace_id=WorkspaceId(uuid4()),
    role=WorkspaceRole.OWNER,
)


class FakeDeploymentStore:
    def __init__(self, deployment: DeploymentRecord, roles: Sequence[AppRoleSummary]) -> None:
        self.deployment = deployment
        self.roles = list(roles)
        self.rate_limits = RateLimitValues()

    def list_by_app(self, workspace_id: WorkspaceId, app_id: AppId) -> list[DeploymentRecord]:
        return [self.deployment]

    def get_deployment(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> DeploymentRecord:
        return self.deployment

    def list_app_roles(self, workspace_id: WorkspaceId, app_id: AppId) -> list[AppRoleSummary]:
        return self.roles

    def create_deployment(
        self, workspace_id: WorkspaceId, app_id: AppId, new: NewDeployment, *, max_per_app: int
    ) -> DeploymentRecord:
        raise NotImplementedError

    def save_widget(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, data: WidgetSettingsInput):
        raise NotImplementedError

    def save_standalone(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, name: str, data: StandaloneDeploymentInput
    ) -> DeploymentRecord:
        raise NotImplementedError

    def save_api(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, data: ApiDeploymentInput):
        raise NotImplementedError

    def rotate_site_key(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, site_key: str):
        raise NotImplementedError

    def delete_deployment(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> None:
        raise NotImplementedError

    def list_chat_pages(self, workspace_id: WorkspaceId, workspace_role: WorkspaceRole) -> list[ChatPage]:
        return []

    def upsert_api_deployment(
        self, workspace_id: WorkspaceId, app_id: AppId, *, default_code: str, data: ApiDeploymentInput
    ) -> DeploymentRecord:
        raise NotImplementedError

    def get_rate_limits(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> RateLimitValues:
        return self.rate_limits

    def set_rate_limits(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, values: RateLimitValues
    ) -> RateLimitValues:
        self.rate_limits = values
        return values

    def add_signing_key(
        self,
        workspace_id: WorkspaceId,
        deployment_id: DeploymentId,
        *,
        label: str,
        key: ValidatedSigningKey,
        max_keys: int,
    ) -> SigningKeyRecord:
        raise NotImplementedError

    def delete_signing_key(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, key_id: SigningKeyId) -> None:
        raise NotImplementedError

    def set_role_mapping(
        self,
        workspace_id: WorkspaceId,
        deployment_id: DeploymentId,
        *,
        mode: RoleMatchMode,
        mappings: Sequence[RoleMappingInput],
    ) -> DeploymentRecord:
        self.deployment = replace(
            self.deployment,
            role_match_mode=mode,
            role_mappings=tuple(
                RoleMappingEntry(external_role=m.external_role, role_id=m.role_id, role_name="mapped") for m in mappings
            ),
        )
        return self.deployment

    def upsert_console_deployment(
        self,
        workspace_id: WorkspaceId,
        app_id: AppId,
        *,
        default_code: str,
        data: ConsoleDeploymentInput,
    ) -> DeploymentRecord:
        raise NotImplementedError

    def find_active_console(
        self, workspace_id: WorkspaceId, workspace_role: WorkspaceRole
    ) -> ActiveConsoleDeployment | None:
        if self.deployment.kind is not DeploymentKind.CONSOLE or not self.deployment.enabled:
            return None
        by_id = {r.id: r.name for r in self.roles}
        for m in self.deployment.role_mappings:
            if m.external_role == workspace_role.value and m.role_id in by_id:
                return ActiveConsoleDeployment(
                    id=self.deployment.id,
                    app_id=self.deployment.app_id,
                    app_name="App",
                    code=self.deployment.code,
                    role=by_id[m.role_id],
                    role_id=m.role_id,
                )
        return None

    def has_enabled_console(self, workspace_id: WorkspaceId) -> bool:
        return self.deployment.kind is DeploymentKind.CONSOLE and self.deployment.enabled

    def ensure_playground(self, workspace_id: WorkspaceId, role_id: RoleId, *, default_code: str) -> PlaygroundTarget:
        role = next((r for r in self.roles if r.id == role_id), None)
        if role is None:
            raise RoleNotFoundError
        self.playground_code = getattr(self, "playground_code", default_code)
        return PlaygroundTarget(
            id=DeploymentId(uuid4()),
            app_id=self.deployment.app_id,
            code=self.playground_code,
            role=role.name,
            role_id=role.id,
        )

    def upsert_account_end_user(
        self,
        workspace_id: WorkspaceId,
        app_id: AppId,
        deployment_id: DeploymentId,
        account_id: AccountId,
    ) -> EndUserId:
        return EndUserId(uuid4())

    def upsert_standalone_deployment(
        self,
        workspace_id: WorkspaceId,
        app_id: AppId,
        *,
        default_code: str,
        data: StandaloneDeploymentInput,
    ) -> DeploymentRecord:
        raise NotImplementedError

    def find_standalone_for_account(
        self,
        workspace_id: WorkspaceId,
        code: str,
        workspace_role: WorkspaceRole,
    ) -> PrivateStandaloneTarget | None:
        if self.deployment.kind is not DeploymentKind.STANDALONE or self.deployment.code != code:
            return None
        mode = StandaloneAccessMode.PUBLIC if self.deployment.anonymous_enabled else StandaloneAccessMode.PRIVATE
        by_id = {r.id: r.name for r in self.roles}
        mapped = next(
            (
                (by_id[m.role_id], m.role_id)
                for m in self.deployment.role_mappings
                if m.external_role == workspace_role.value and m.role_id in by_id
            ),
            (None, None),
        )
        return PrivateStandaloneTarget(
            id=self.deployment.id,
            app_id=self.deployment.app_id,
            access_mode=mode,
            mapped_role=mapped[0],
            mapped_role_id=mapped[1],
        )


def _build_fixture(
    *,
    mode: RoleMatchMode = RoleMatchMode.DIRECT,
    mappings: tuple[RoleMappingEntry, ...] = (),
) -> tuple[DeploymentService, ec.EllipticCurvePrivateKey, str, AppRoleSummary, AppRoleSummary]:
    priv = ec.generate_private_key(ec.SECP256R1())
    validated = PyJwkSigningKeyValidator(lambda: "key_static123456").validate(
        json.loads(ECAlgorithm.to_jwk(priv.public_key()))
    )
    key_record = SigningKeyRecord(
        id=SigningKeyId(uuid4()),
        kid=validated.kid,
        label="Web",
        jwk_thumbprint=validated.jwk_thumbprint,
        public_jwk=validated.public_jwk,
        created_at=NOW,
    )
    vip_role = AppRoleSummary(id=RoleId(uuid4()), name="vip", prompt_published=True)
    draft_role = AppRoleSummary(id=RoleId(uuid4()), name="staff", prompt_published=False)
    dep = DeploymentRecord(
        id=DeploymentId(uuid4()),
        app_id=AppId(uuid4()),
        kind=DeploymentKind.WIDGET,
        name="Web widget",
        code="abc123def456",
        enabled=True,
        site_key="pk_1",
        allowed_origins=("https://host.example",),
        anonymous_enabled=False,
        anonymous_role_id=None,
        jwt_issuer="https://host.example",
        jwt_audience="harness",
        jwks_url=None,
        roles_claim="roles",
        role_match_mode=mode,
        signing_keys=(key_record,),
        role_mappings=mappings,
        created_at=NOW,
    )
    accounts = InMemoryAccounts()
    accounts.complete_setup("W", NewAccount("owner@example.com", "Owner", "h"), NOW)
    service = DeploymentService(
        store=FakeDeploymentStore(dep, (vip_role, draft_role)),
        accounts=accounts,
        key_validator=PyJwkSigningKeyValidator(),
        inspector=CompositeHostTokenVerifier(),
        widget_tokens=JwtWidgetTokenCodec(b"s" * 32, 3600, lambda: NOW),
        clock=lambda: NOW,
        max_signing_keys=5,
        widget_token_ttl=3600,
        rate_limit_ceilings=RateLimitCeilings(),
    )
    return service, priv, validated.kid, vip_role, draft_role


def test_verify_token_reports_valid_token_and_unpublished_prompt_warning() -> None:
    service, priv, kid, vip_role, draft_role = _build_fixture()
    token = jwt.encode(
        {
            "iss": "https://host.example",
            "aud": "harness",
            "sub": "user-9",
            "exp": int((NOW + timedelta(minutes=10)).timestamp()),
            "name": "Linh",
            "roles": ["  STAFF ", "VIP", "unknown"],
        },
        priv,
        algorithm="ES256",
        headers={"kid": kid},
    )

    report = service.verify_token(
        CALLER, service.store.get_deployment(CALLER.workspace_id, DeploymentId(uuid4())).id, token
    )

    assert report.valid is True
    assert report.failure_reason is None
    assert (report.key_source, report.subject, report.expires_in_seconds) == (KeySource.SIGNING_KEY, "user-9", 600)
    assert (report.issuer_ok, report.audience_ok, dict(report.attributes)) == (True, True, {"name": "Linh"})
    assert report.raw_roles == ("staff", "vip", "unknown")
    assert [(r.id, r.name, r.prompt_published) for r in report.matched_roles] == [
        (draft_role.id, "staff", False),
        (vip_role.id, "vip", True),
    ]
    assert report.unmatched_roles == ("unknown",)


def test_verify_token_still_evaluates_roles_when_sample_token_is_expired() -> None:
    service, priv, kid, vip_role, _ = _build_fixture()
    dep_id = service.store.get_deployment(CALLER.workspace_id, DeploymentId(uuid4())).id
    expired_token = jwt.encode(
        {
            "iss": "https://host.example",
            "aud": ["other", "harness"],
            "sub": "user-9",
            "exp": int((NOW - timedelta(minutes=5)).timestamp()),
            "roles": ["VIP"],
        },
        priv,
        algorithm="ES256",
        headers={"kid": kid},
    )

    report = service.verify_token(CALLER, dep_id, expired_token)

    assert (report.valid, report.failure_reason) == (False, TokenFailureReason.EXPIRED)
    assert report.expires_in_seconds == -300
    assert (report.issuer_ok, report.audience_ok) == (True, True)
    assert [r.id for r in report.matched_roles] == [vip_role.id]


def test_verify_token_returns_empty_claims_when_signature_or_header_fails() -> None:
    service, _, kid, _, _ = _build_fixture()
    dep_id = service.store.get_deployment(CALLER.workspace_id, DeploymentId(uuid4())).id
    wrong_key = ec.generate_private_key(ec.SECP256R1())
    forged = jwt.encode(
        {"sub": "attacker", "roles": ["vip"], "exp": int((NOW + timedelta(minutes=5)).timestamp())},
        wrong_key,
        algorithm="ES256",
        headers={"kid": kid},
    )
    missing_kid = jwt.encode(
        {"sub": "u", "exp": int((NOW + timedelta(minutes=5)).timestamp())},
        wrong_key,
        algorithm="ES256",
    )

    bad_sig = service.verify_token(CALLER, dep_id, forged)
    assert (bad_sig.valid, bad_sig.failure_reason, bad_sig.subject, bad_sig.raw_roles) == (
        False,
        TokenFailureReason.INVALID_SIGNATURE,
        None,
        (),
    )
    no_kid = service.verify_token(CALLER, dep_id, missing_kid)
    assert (no_kid.valid, no_kid.failure_reason) == (False, TokenFailureReason.MISSING_KID)


def test_set_role_mapping_normalizes_and_rejects_duplicates() -> None:
    service, _, _, vip_role, _ = _build_fixture()
    dep_id = service.store.get_deployment(CALLER.workspace_id, DeploymentId(uuid4())).id

    with pytest.raises(InvalidRoleMappingError):
        service.set_role_mapping(
            CALLER,
            dep_id,
            mode=RoleMatchMode.EXPLICIT,
            mappings=[
                RoleMappingInput(external_role="VIP", role_id=vip_role.id),
                RoleMappingInput(external_role="  vip  ", role_id=vip_role.id),
            ],
        )


def test_console_deployment_rejects_jwt_operations_and_enforces_mapped_workspace_role() -> None:
    service, _, _, vip_role, _ = _build_fixture()
    store = service.store
    accounts = service.accounts
    assert isinstance(store, FakeDeploymentStore)
    assert isinstance(accounts, InMemoryAccounts)
    assert accounts.setup_workspace is not None
    owner_account = accounts.list_members(accounts.setup_workspace)[0].account
    owner_caller = AdminCaller(
        account_id=owner_account.id,
        workspace_id=accounts.setup_workspace,
        role=WorkspaceRole.OWNER,
    )
    store.deployment = replace(
        store.deployment,
        kind=DeploymentKind.CONSOLE,
        enabled=True,
        signing_keys=(),
        role_mappings=(RoleMappingEntry(external_role="owner", role_id=vip_role.id, role_name="vip"),),
    )

    with pytest.raises(InvalidDeploymentKindError):
        service.verify_token(owner_caller, store.deployment.id, "any-token")

    with pytest.raises(ConsoleReservedError):  # spec P4-03: the Setup Agent is the only Admin UI assistant
        service.upsert_console(owner_caller, store.deployment.app_id, ConsoleDeploymentInput(enabled=True))

    owner_session = service.issue_console_session(owner_caller)
    assert owner_session.caller.role == "vip"

    admin_member = accounts.add_member(
        accounts.setup_workspace, NewAccount("admin@example.com", "Admin", "h"), WorkspaceRole.ADMIN
    )
    admin_caller = AdminCaller(
        account_id=admin_member.account.id,
        workspace_id=accounts.setup_workspace,
        role=WorkspaceRole.ADMIN,
    )
    with pytest.raises(ConsoleRoleNotMappedError):
        service.issue_console_session(admin_caller)

    store.deployment = replace(
        store.deployment,
        kind=DeploymentKind.STANDALONE,
        anonymous_enabled=False,
        code="priv-page",
        role_mappings=(RoleMappingEntry(external_role="owner", role_id=vip_role.id, role_name="vip"),),
    )
    assert service.issue_standalone_session(owner_caller, "priv-page").caller.role == "vip"
    with pytest.raises(StandaloneRoleNotMappedError):
        service.issue_standalone_session(admin_caller, "priv-page")


def test_playground_session_chats_as_the_chosen_role_on_one_hidden_deployment() -> None:
    service, _, _, vip_role, _ = _build_fixture()
    accounts = service.accounts
    assert isinstance(accounts, InMemoryAccounts)
    assert accounts.setup_workspace is not None
    owner = accounts.list_members(accounts.setup_workspace)[0].account
    caller = AdminCaller(account_id=owner.id, workspace_id=accounts.setup_workspace, role=WorkspaceRole.OWNER)

    first = service.issue_playground_session(caller, vip_role.id)
    second = service.issue_playground_session(caller, vip_role.id)

    assert first.session.caller.role == "vip"
    assert first.session.caller.role_ids == (vip_role.id,)
    assert first.code == second.code
    with pytest.raises(RoleNotFoundError):
        service.issue_playground_session(caller, RoleId(uuid4()))


def _admin() -> AdminCaller:
    return AdminCaller(workspace_id=WorkspaceId(uuid4()), account_id=AccountId(uuid4()), role=WorkspaceRole.OWNER)


def test_rate_limits_report_saved_values_ceilings_and_effective_limits() -> None:
    service, *_ = _build_fixture()
    service = replace(service, rate_limit_ceilings=RateLimitCeilings(messages_per_end_user_per_minute=60))
    deployment_id = DeploymentId(uuid4())

    unsaved = service.get_rate_limits(_admin(), deployment_id)
    assert (unsaved.effective.messages_per_end_user_per_minute, unsaved.effective.max_active_runs) == (20, 20)

    report = service.set_rate_limits(
        _admin(),
        deployment_id,
        RateLimitValues(
            messages_per_end_user_per_minute=10,
            messages_per_deployment_per_minute=0,
            max_active_runs=None,
            session_starts_per_ip_per_minute=50,
        ),
    )
    assert report.values.messages_per_end_user_per_minute == 10
    assert report.ceilings.messages_per_end_user_per_minute == 60
    assert (
        report.effective.messages_per_end_user_per_minute,
        report.effective.messages_per_deployment_per_minute,
        report.effective.max_active_runs,
        report.effective.session_starts_per_ip_per_minute,
    ) == (10, 0, 20, 50)


@pytest.mark.parametrize(
    ("values", "error"),
    [
        (RateLimitValues(messages_per_end_user_per_minute=100), LimitAboveCeilingError),
        (RateLimitValues(max_active_runs=-1), InvalidRateLimitsError),
        (RateLimitValues(session_starts_per_ip_per_minute=100_001), InvalidRateLimitsError),
    ],
)
def test_rate_limits_outside_bounds_are_refused(values: RateLimitValues, error: type[Exception]) -> None:
    service, *_ = _build_fixture()
    service = replace(service, rate_limit_ceilings=RateLimitCeilings(messages_per_end_user_per_minute=60))

    with pytest.raises(error):
        service.set_rate_limits(_admin(), DeploymentId(uuid4()), values)

    assert service.get_rate_limits(_admin(), DeploymentId(uuid4())).values == RateLimitValues()
