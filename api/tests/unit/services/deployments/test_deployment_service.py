"""Unit tests for `DeploymentService`, including single-pass dry-run token inspection."""

import json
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
from enums.channels import ChannelConnectionState, ChannelReceiveMode
from enums.deployments import DeploymentKind, KeySource, StandaloneAccessMode, TokenFailureReason
from libs.caller import AccountId, AdminCaller, AppId, DeploymentId, EndUserCaller, EndUserId, WorkspaceId
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.accounts.contracts import NewAccount
from services.apps.contracts import AppNotFoundError
from services.channels.contracts import ChannelDeploymentSettings, ConnectionId
from services.deployments.contracts import (
    ActiveConsoleDeployment,
    ApiDeploymentInput,
    ChannelDeploymentInput,
    ChatPage,
    ConsoleAdminsOnlyError,
    ConsoleDeploymentInput,
    ConsoleReservedError,
    DeploymentPatch,
    DeploymentRecord,
    InvalidDeploymentKindError,
    InvalidDeploymentSettingsError,
    InvalidRateLimitsError,
    LimitAboveCeilingError,
    NewDeployment,
    PlaygroundTarget,
    PrivateStandaloneTarget,
    RateLimitCeilings,
    RateLimitValues,
    SigningKeyId,
    SigningKeyRecord,
    StandaloneDeploymentInput,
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
    def __init__(self, deployment: DeploymentRecord) -> None:
        self.deployment = deployment
        self.rate_limits = RateLimitValues()

    def list_by_app(self, workspace_id: WorkspaceId, app_id: AppId) -> list[DeploymentRecord]:
        return [self.deployment]

    def get_deployment(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> DeploymentRecord:
        return self.deployment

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

    def save_channel(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, data: ChannelDeploymentInput):
        raise NotImplementedError

    def rotate_site_key(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, site_key: str):
        raise NotImplementedError

    def delete_deployment(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> None:
        raise NotImplementedError

    def list_chat_pages(self, workspace_id: WorkspaceId) -> list[ChatPage]:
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

    def upsert_console_deployment(
        self,
        workspace_id: WorkspaceId,
        app_id: AppId,
        *,
        default_code: str,
        data: ConsoleDeploymentInput,
    ) -> DeploymentRecord:
        raise NotImplementedError

    def find_active_console(self, workspace_id: WorkspaceId) -> ActiveConsoleDeployment | None:
        if self.deployment.kind is not DeploymentKind.CONSOLE or not self.deployment.enabled:
            return None
        return ActiveConsoleDeployment(
            id=self.deployment.id, app_id=self.deployment.app_id, app_name="App", code=self.deployment.code
        )

    def ensure_playground(self, workspace_id: WorkspaceId, app_id: AppId, *, default_code: str) -> PlaygroundTarget:
        if app_id != self.deployment.app_id:
            raise AppNotFoundError
        self.playground_code = getattr(self, "playground_code", default_code)
        return PlaygroundTarget(id=DeploymentId(uuid4()), app_id=app_id, code=self.playground_code)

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

    def find_standalone_for_account(self, workspace_id: WorkspaceId, code: str) -> PrivateStandaloneTarget | None:
        if self.deployment.kind is not DeploymentKind.STANDALONE or self.deployment.code != code:
            return None
        mode = StandaloneAccessMode.PUBLIC if self.deployment.anonymous_enabled else StandaloneAccessMode.PRIVATE
        return PrivateStandaloneTarget(id=self.deployment.id, app_id=self.deployment.app_id, access_mode=mode)


def _build_fixture() -> tuple[DeploymentService, ec.EllipticCurvePrivateKey, str]:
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
        jwt_issuer="https://host.example",
        jwt_audience="dawkeep",
        jwks_url=None,
        signing_keys=(key_record,),
        created_at=NOW,
    )
    accounts = InMemoryAccounts()
    accounts.complete_setup("W", NewAccount("owner@example.com", "Owner", "h"), NOW)
    service = DeploymentService(
        store=FakeDeploymentStore(dep),
        accounts=accounts,
        key_validator=PyJwkSigningKeyValidator(),
        inspector=CompositeHostTokenVerifier(GuardedOutboundHttp(OutboundPolicy())),
        widget_tokens=JwtWidgetTokenCodec(b"s" * 32, 3600, lambda: NOW),
        clock=lambda: NOW,
        max_signing_keys=5,
        widget_token_ttl=3600,
        rate_limit_ceilings=lambda: RateLimitCeilings(),
    )
    return service, priv, validated.kid


def test_verify_token_reports_a_valid_token() -> None:
    service, priv, kid = _build_fixture()
    token = jwt.encode(
        {
            "iss": "https://host.example",
            "aud": "dawkeep",
            "sub": "user-9",
            "exp": int((NOW + timedelta(minutes=10)).timestamp()),
            "name": "Linh",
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


def test_verify_token_still_evaluates_claims_when_sample_token_is_expired() -> None:
    service, priv, kid = _build_fixture()
    dep_id = service.store.get_deployment(CALLER.workspace_id, DeploymentId(uuid4())).id
    expired_token = jwt.encode(
        {
            "iss": "https://host.example",
            "aud": ["other", "dawkeep"],
            "sub": "user-9",
            "exp": int((NOW - timedelta(minutes=5)).timestamp()),
        },
        priv,
        algorithm="ES256",
        headers={"kid": kid},
    )

    report = service.verify_token(CALLER, dep_id, expired_token)

    assert (report.valid, report.failure_reason) == (False, TokenFailureReason.EXPIRED)
    assert report.expires_in_seconds == -300
    assert (report.issuer_ok, report.audience_ok) == (True, True)


def test_verify_token_returns_empty_claims_when_signature_or_header_fails() -> None:
    service, _, kid = _build_fixture()
    dep_id = service.store.get_deployment(CALLER.workspace_id, DeploymentId(uuid4())).id
    wrong_key = ec.generate_private_key(ec.SECP256R1())
    forged = jwt.encode(
        {"sub": "attacker", "exp": int((NOW + timedelta(minutes=5)).timestamp())},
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
    assert (bad_sig.valid, bad_sig.failure_reason, bad_sig.subject, dict(bad_sig.attributes)) == (
        False,
        TokenFailureReason.INVALID_SIGNATURE,
        None,
        {},
    )
    no_kid = service.verify_token(CALLER, dep_id, missing_kid)
    assert (no_kid.valid, no_kid.failure_reason) == (False, TokenFailureReason.MISSING_KID)


def test_console_is_for_owners_and_admins_and_private_pages_for_every_member() -> None:
    service, _, _ = _build_fixture()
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
    )

    with pytest.raises(InvalidDeploymentKindError):
        service.verify_token(owner_caller, store.deployment.id, "any-token")

    with pytest.raises(ConsoleReservedError):  # spec P4-03: the Setup Agent is the only Admin UI assistant
        service.upsert_console(owner_caller, store.deployment.app_id, ConsoleDeploymentInput(enabled=True))

    owner_session = service.issue_console_session(owner_caller)
    assert owner_session.caller.deployment_id == store.deployment.id

    member = accounts.add_member(
        accounts.setup_workspace, NewAccount("member@example.com", "Member", "h"), WorkspaceRole.MEMBER
    )
    member_caller = AdminCaller(
        account_id=member.account.id,
        workspace_id=accounts.setup_workspace,
        role=WorkspaceRole.MEMBER,
    )
    with pytest.raises(ConsoleAdminsOnlyError):
        service.issue_console_session(member_caller)

    store.deployment = replace(
        store.deployment, kind=DeploymentKind.STANDALONE, anonymous_enabled=False, code="priv-page"
    )
    assert service.issue_standalone_session(owner_caller, "priv-page").caller.deployment_id == store.deployment.id
    member_session = service.issue_standalone_session(member_caller, "priv-page").caller
    assert isinstance(member_session, EndUserCaller)
    assert member_session.attributes["email"] == "member@example.com"


def test_playground_session_chats_with_the_app_on_one_hidden_deployment() -> None:
    service, _, _ = _build_fixture()
    accounts = service.accounts
    assert isinstance(accounts, InMemoryAccounts)
    assert accounts.setup_workspace is not None
    owner = accounts.list_members(accounts.setup_workspace)[0].account
    caller = AdminCaller(account_id=owner.id, workspace_id=accounts.setup_workspace, role=WorkspaceRole.OWNER)

    app_id = service.store.get_deployment(caller.workspace_id, DeploymentId(uuid4())).app_id
    first = service.issue_playground_session(caller, app_id)
    second = service.issue_playground_session(caller, app_id)

    assert first.session.caller.app_id == app_id
    assert first.code == second.code
    with pytest.raises(AppNotFoundError):
        service.issue_playground_session(caller, AppId(uuid4()))


def _admin() -> AdminCaller:
    return AdminCaller(workspace_id=WorkspaceId(uuid4()), account_id=AccountId(uuid4()), role=WorkspaceRole.OWNER)


def test_rate_limits_report_saved_values_ceilings_and_effective_limits() -> None:
    service, *_ = _build_fixture()
    service = replace(service, rate_limit_ceilings=lambda: RateLimitCeilings(messages_per_end_user_per_minute=60))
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
    service = replace(service, rate_limit_ceilings=lambda: RateLimitCeilings(messages_per_end_user_per_minute=60))

    with pytest.raises(error):
        service.set_rate_limits(_admin(), DeploymentId(uuid4()), values)

    assert service.get_rate_limits(_admin(), DeploymentId(uuid4())).values == RateLimitValues()


def test_update_channel_swaps_connection_after_validating_and_disconnects_old_bot() -> None:
    old_conn = ConnectionId(uuid4())
    new_conn = ConnectionId(uuid4())
    events: list[str] = []

    class FakeChannelStore(FakeDeploymentStore):
        def save_channel(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, data: ChannelDeploymentInput):
            del workspace_id, deployment_id
            events.append(f"save:{data.connection_id}")
            self.deployment = replace(
                self.deployment,
                name=data.name,
                enabled=data.enabled,
                history_enabled=data.history_enabled,
                connection_id=data.connection_id or self.deployment.connection_id,
                channel_settings=data.settings,
            )
            return self.deployment

    class FakeHooks:
        def prepare_create(self, workspace_id, connection_id, receive_mode):
            raise NotImplementedError

        def prepare_swap(self, workspace_id, channel, connection_id, current):
            del workspace_id, channel, connection_id
            events.append("prepare_swap")
            return replace(current, connection_state=ChannelConnectionState.DISCONNECTED, connection_error=None)

        def validate_update(self, channel, current, patch):
            del channel, patch
            events.append("validate_update")
            return current

        def sync_live(self, workspace_id, deployment, *, previous_enabled, previous_mode):
            del workspace_id
            events.append(f"sync_live:{previous_enabled}:{previous_mode}")
            return deployment

        def disconnect(self, workspace_id, deployment):
            del workspace_id
            events.append(f"disconnect:{deployment.connection_id}")

    channel_dep = DeploymentRecord(
        id=DeploymentId(uuid4()),
        app_id=AppId(uuid4()),
        kind=DeploymentKind.CHANNEL,
        name="Telegram",
        code="tg_1",
        enabled=True,
        site_key=None,
        allowed_origins=(),
        anonymous_enabled=False,
        jwt_issuer=None,
        jwt_audience=None,
        jwks_url=None,
        signing_keys=(),
        created_at=datetime.now(UTC),
        connection_id=old_conn,
        channel="telegram",
        channel_settings=ChannelDeploymentSettings(receive_mode=ChannelReceiveMode.POLLING),
    )
    service, *_ = _build_fixture()
    store = FakeChannelStore(deployment=channel_dep)
    service = replace(service, store=store, channel_hooks=FakeHooks())

    with pytest.raises(InvalidDeploymentSettingsError):
        service.update(
            _admin(), channel_dep.id, DeploymentPatch(fields=frozenset({"connection_id"}), connection_id=None)
        )
    assert events == []

    updated = service.update(
        _admin(), channel_dep.id, DeploymentPatch(fields=frozenset({"connection_id"}), connection_id=new_conn)
    )
    assert updated.connection_id == new_conn
    assert events == [
        "prepare_swap",
        "validate_update",
        f"disconnect:{old_conn}",
        f"save:{new_conn}",
        "sync_live:False:None",
    ]
