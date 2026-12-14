"""API key management and `/v1` admission (spec P2-06 examples 1, 2, 5, 6, 8, 9, 13)."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from enums.accounts import WorkspaceRole
from enums.deployments import ApiKeyIdentityMode
from libs.caller import AccountId, AdminCaller, AppId, DeploymentId, EndUserId, RoleId, WorkspaceId
from services.api_keys.contracts import (
    ApiKeyId,
    ApiKeyPrincipal,
    ApiKeyRecord,
    IdentityModeMismatchError,
    InvalidApiKeyError,
    InvalidApiKeySettingsError,
    InvalidExternalUserIdError,
    InvalidUserTokenError,
    NewApiKey,
)
from services.api_keys.service import ApiAdmissionService, ApiKeyService, digest
from services.widget.contracts import (
    EndUserTarget,
    HostClaims,
    InvalidHostTokenError,
    NoAllowedRoleError,
    PublicApp,
)

NOW = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
WORKSPACE = WorkspaceId(uuid4())
APP = AppId(uuid4())
DEPLOYMENT = DeploymentId(uuid4())
GUEST = RoleId(uuid4())
SECRET = "harness_sk_" + "a" * 43


@dataclass
class Store:
    principal: ApiKeyPrincipal | None = None
    created: list[NewApiKey] = field(default_factory=list)
    touched: list[datetime] = field(default_factory=list)

    def create(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, key: NewApiKey, *, max_keys: int):
        self.created.append(key)
        return ApiKeyRecord(
            id=ApiKeyId(uuid4()),
            deployment_id=deployment_id,
            name=key.name,
            identity_mode=key.identity_mode,
            role_ids=key.role_ids,
            key_prefix=key.key_prefix,
            created_at=NOW,
            last_used_at=None,
        )

    def list_keys(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> list[ApiKeyRecord]:
        return []

    def delete(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, key_id: ApiKeyId) -> None: ...

    def find_by_hash(self, key_hash: str) -> ApiKeyPrincipal | None:
        return self.principal if self.principal and key_hash == digest(SECRET) else None

    def touch(self, key_id: ApiKeyId, now: datetime, older_than: datetime) -> None:
        self.touched.append(now)


@dataclass
class EndUsers:
    subjects: list[str] = field(default_factory=list)

    def upsert(self, app: EndUserTarget, subject: str, is_anonymous: bool) -> EndUserId:
        self.subjects.append(subject)
        return EndUserId(uuid4())


@dataclass
class Directory:
    app: PublicApp | None

    def find_api_deployment(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> PublicApp | None:
        return self.app

    def find_by_code(self, app_code: str) -> PublicApp | None:
        return None

    def find_embed_by_code(self, app_code: str):  # pragma: no cover - not used here
        return None

    def find_standalone_by_code(self, code: str):  # pragma: no cover - not used here
        return None


@dataclass
class HostTokens:
    claims: HostClaims | None

    def verify(self, token: str, app: PublicApp) -> HostClaims:
        if self.claims is None:
            raise InvalidHostTokenError
        return self.claims


def principal(mode: ApiKeyIdentityMode, roles: tuple[tuple[RoleId, str], ...] = ((GUEST, "guest"),)) -> ApiKeyPrincipal:
    return ApiKeyPrincipal(
        key_id=ApiKeyId(uuid4()),
        workspace_id=WORKSPACE,
        app_id=APP,
        deployment_id=DEPLOYMENT,
        identity_mode=mode,
        roles=roles,
        last_used_at=None,
    )


PORTAL = PublicApp(
    workspace_id=WORKSPACE,
    app_id=APP,
    deployment_id=DEPLOYMENT,
    site_key="",
    role_ids={"guest": GUEST},
    anonymous_enabled=False,
    anonymous_role=None,
    jwt_issuer=None,
    jwt_audience=None,
    jwks_url="https://host.example/jwks.json",
    roles_claim="roles",
)


def admission(
    found: ApiKeyPrincipal | None, *, claims: HostClaims | None = None, app: PublicApp | None = PORTAL
) -> tuple[ApiAdmissionService, Store, EndUsers]:
    store, end_users = Store(principal=found), EndUsers()
    service = ApiAdmissionService(
        store=store, directory=Directory(app), end_users=end_users, host_tokens=HostTokens(claims), clock=lambda: NOW
    )
    return service, store, end_users


ADMIN = AdminCaller(workspace_id=WORKSPACE, account_id=AccountId(uuid4()), role=WorkspaceRole.OWNER)


def test_created_key_returns_the_secret_once_and_stores_prefix_and_digest() -> None:
    store = Store()
    created = ApiKeyService(store=store, max_keys=10, make_secret=lambda: SECRET).create(
        ADMIN, DEPLOYMENT, name=" Telegram ", identity_mode=ApiKeyIdentityMode.FIXED_ROLES, role_ids=(GUEST, GUEST)
    )

    assert created.secret == SECRET
    assert store.created == [
        NewApiKey(
            name="Telegram",
            identity_mode=ApiKeyIdentityMode.FIXED_ROLES,
            role_ids=(GUEST,),
            key_prefix=SECRET[:12],
            key_hash=digest(SECRET),
        )
    ]


@pytest.mark.parametrize(
    ("name", "mode", "roles"),
    [
        ("", ApiKeyIdentityMode.FIXED_ROLES, (GUEST,)),
        ("x" * 129, ApiKeyIdentityMode.FIXED_ROLES, (GUEST,)),
        ("Bot", ApiKeyIdentityMode.FIXED_ROLES, ()),
        ("Bot", ApiKeyIdentityMode.VERIFIED_USER, (GUEST,)),
    ],
)
def test_invalid_key_settings_are_refused(name: str, mode: ApiKeyIdentityMode, roles: tuple[RoleId, ...]) -> None:
    with pytest.raises(InvalidApiKeySettingsError):
        ApiKeyService(store=Store(), max_keys=10).create(
            ADMIN, DEPLOYMENT, name=name, identity_mode=mode, role_ids=roles
        )


def test_fixed_roles_key_admits_an_external_user_scoped_per_deployment() -> None:
    service, store, end_users = admission(principal(ApiKeyIdentityMode.FIXED_ROLES))

    api = service.admit(SECRET, external_user_id="tg-1", user_token=None)

    assert (api.caller.roles, api.caller.role_ids, dict(api.caller.attributes)) == (
        ("guest",),
        (GUEST,),
        {"id": "tg-1"},
    )
    assert end_users.subjects == ["external:tg-1"]
    assert store.touched == [NOW]


def test_fixed_roles_key_without_external_user_is_one_shared_user() -> None:
    found = principal(ApiKeyIdentityMode.FIXED_ROLES)
    service, _, end_users = admission(found)

    service.admit(SECRET, external_user_id=None, user_token=None)

    assert end_users.subjects == [f"api-key:{found.key_id}"]


def test_last_used_is_written_at_most_once_a_minute() -> None:
    service, store, _ = admission(
        _with_last_used(principal(ApiKeyIdentityMode.FIXED_ROLES), NOW - timedelta(seconds=30))
    )

    service.admit(SECRET, external_user_id=None, user_token=None)

    assert store.touched == []


def _with_last_used(found: ApiKeyPrincipal, when: datetime) -> ApiKeyPrincipal:
    return ApiKeyPrincipal(
        key_id=found.key_id,
        workspace_id=found.workspace_id,
        app_id=found.app_id,
        deployment_id=found.deployment_id,
        identity_mode=found.identity_mode,
        roles=found.roles,
        last_used_at=when,
    )


@pytest.mark.parametrize("secret", [None, "", "harness_sk_other"])
def test_missing_or_unknown_key_is_refused(secret: str | None) -> None:
    service, _, _ = admission(principal(ApiKeyIdentityMode.FIXED_ROLES))
    with pytest.raises(InvalidApiKeyError):
        service.admit(secret, external_user_id=None, user_token=None)


@pytest.mark.parametrize(("external", "token"), [(None, "a.b.c")])
def test_fixed_roles_key_refuses_a_user_token(external: str | None, token: str) -> None:
    service, _, _ = admission(principal(ApiKeyIdentityMode.FIXED_ROLES))
    with pytest.raises(IdentityModeMismatchError):
        service.admit(SECRET, external_user_id=external, user_token=token)


@pytest.mark.parametrize("external", ["", "x" * 129, "tg\n1", "tg\x001"])
def test_invalid_external_user_id_is_refused(external: str) -> None:
    service, _, _ = admission(principal(ApiKeyIdentityMode.FIXED_ROLES))
    with pytest.raises(InvalidExternalUserIdError):
        service.admit(SECRET, external_user_id=external, user_token=None)


def test_fixed_roles_key_whose_roles_were_deleted_has_no_allowed_role() -> None:
    service, _, _ = admission(principal(ApiKeyIdentityMode.FIXED_ROLES, roles=()))
    with pytest.raises(NoAllowedRoleError):
        service.admit(SECRET, external_user_id=None, user_token=None)


def test_verified_user_key_takes_identity_and_roles_from_the_token() -> None:
    claims = HostClaims(subject="u-42", roles=("guest", "unknown"), attributes={"email": "u@example.com"})
    service, _, end_users = admission(principal(ApiKeyIdentityMode.VERIFIED_USER, roles=()), claims=claims)

    api = service.admit(SECRET, external_user_id=None, user_token="signed")

    assert (api.caller.roles, api.caller.role_ids) == (("guest",), (GUEST,))
    assert dict(api.caller.attributes) == {"id": "u-42", "email": "u@example.com"}
    assert end_users.subjects == ["u-42"]


def test_verified_user_key_refuses_bad_tokens_and_external_ids() -> None:
    found = principal(ApiKeyIdentityMode.VERIFIED_USER, roles=())
    no_claims, _, _ = admission(found, claims=None)
    no_role, _, _ = admission(found, claims=HostClaims(subject="u", roles=("admin",), attributes={}))

    with pytest.raises(InvalidUserTokenError):
        no_claims.admit(SECRET, external_user_id=None, user_token=None)
    with pytest.raises(InvalidUserTokenError):
        no_claims.admit(SECRET, external_user_id=None, user_token="forged")
    with pytest.raises(NoAllowedRoleError):
        no_role.admit(SECRET, external_user_id=None, user_token="signed")
    with pytest.raises(IdentityModeMismatchError):
        no_claims.admit(SECRET, external_user_id="tg-1", user_token="signed")
