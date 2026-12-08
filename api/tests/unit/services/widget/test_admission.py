"""Widget admission rules with fake ports."""

from dataclasses import replace
from uuid import uuid4

import pytest

from enums.deployments import RoleMatchMode, StandaloneAccessMode
from libs.caller import AnonymousCaller, AppId, ChatCaller, DeploymentId, EndUserCaller, EndUserId, RoleId, WorkspaceId
from services.widget.admission import WidgetAdmissionService
from services.widget.contracts import (
    AnonymousAccessDeniedError,
    EmbedSettings,
    EndUserTarget,
    HostAuthNotConfiguredError,
    HostClaims,
    NoAllowedRoleError,
    OriginNotAllowedError,
    PublicApp,
    StandaloneInfo,
    UnknownAppError,
)
from tests.fakes.rate_limits import OpenGate

CUSTOMER, GUEST = RoleId(uuid4()), RoleId(uuid4())

APP = PublicApp(
    workspace_id=WorkspaceId(uuid4()),
    app_id=AppId(uuid4()),
    deployment_id=DeploymentId(uuid4()),
    site_key="pk_right",
    role_ids={"customer": CUSTOMER, "guest": GUEST},
    anonymous_enabled=True,
    anonymous_role="guest",
    jwt_issuer=None,
    jwt_audience=None,
    jwks_url="https://host.example/jwks.json",
    roles_claim="roles",
    allowed_origins=("https://host.example",),
)

HOST = "https://host.example"
IP = "203.0.113.7"


class Directory:
    def __init__(self, app: PublicApp) -> None:
        self.app = app

    def find_api_deployment(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> PublicApp | None:
        return None

    def find_by_code(self, app_code: str) -> PublicApp | None:
        return self.app if app_code == "code" else None

    def find_embed_by_code(self, app_code: str) -> EmbedSettings | None:
        if app_code == "console-code":
            return EmbedSettings(
                allowed_origins=(),
                anonymous_enabled=False,
                host_sign_in=False,
                allow_same_origin=True,
                console_sign_in=True,
            )
        if app_code != "code":
            return None
        return EmbedSettings(
            allowed_origins=self.app.allowed_origins,
            anonymous_enabled=bool(self.app.anonymous_enabled and self.app.anonymous_role),
            host_sign_in=self.app.has_host_auth,
        )

    def find_standalone_by_code(self, code: str) -> StandaloneInfo | None:
        if code == "pub-s":
            return StandaloneInfo(
                workspace_id=self.app.workspace_id,
                app_id=self.app.app_id,
                deployment_id=DeploymentId(uuid4()),
                app_name="Support",
                deployment_name="Standalone chat",
                access_mode=StandaloneAccessMode.PUBLIC,
                anonymous_role="guest",
                anonymous_role_id=GUEST,
                history_enabled=True,
            )
        if code == "priv-s":
            return StandaloneInfo(
                workspace_id=self.app.workspace_id,
                app_id=self.app.app_id,
                deployment_id=DeploymentId(uuid4()),
                app_name="Support",
                deployment_name="Standalone chat",
                access_mode=StandaloneAccessMode.PRIVATE,
                anonymous_role=None,
                anonymous_role_id=None,
                history_enabled=True,
            )
        return None


class EndUsers:
    def __init__(self) -> None:
        self.ids: dict[str, EndUserId] = {}

    def upsert(self, app: EndUserTarget, subject: str, is_anonymous: bool) -> EndUserId:
        return self.ids.setdefault(subject, EndUserId(uuid4()))


class HostTokens:
    def __init__(self, claims: HostClaims) -> None:
        self.claims = claims

    def verify(self, token: str, app: PublicApp) -> HostClaims:
        return self.claims


class Tokens:
    def issue(self, caller: ChatCaller) -> str:
        return "widget-token"

    def decode(self, token: str) -> ChatCaller:
        raise NotImplementedError


def service(app: PublicApp = APP, roles: tuple[str, ...] = ("customer",)) -> WidgetAdmissionService:
    claims = HostClaims(subject="user-1", roles=roles, attributes={"name": "An"})
    return WidgetAdmissionService(
        directory=Directory(app),
        end_users=EndUsers(),
        host_tokens=HostTokens(claims),
        widget_tokens=Tokens(),
        token_ttl=60,
        gate=OpenGate(),
    )


def test_host_user_keeps_only_app_roles_in_host_order() -> None:
    session = service(roles=("admin", "guest", "customer")).admit_host_user("code", "t", client_ip=IP)

    assert isinstance(session.caller, EndUserCaller)
    assert session.caller.deployment_id == APP.deployment_id
    assert session.caller.roles == ("guest", "customer")
    assert session.caller.role_ids == (GUEST, CUSTOMER)
    assert session.caller.attributes == {"id": "user-1", "name": "An"}


def test_host_user_without_app_role_or_host_auth_is_refused() -> None:
    with pytest.raises(NoAllowedRoleError):
        service(roles=("admin",)).admit_host_user("code", "t", client_ip=IP)
    with pytest.raises(HostAuthNotConfiguredError):
        service(app=replace(APP, jwks_url=None)).admit_host_user("code", "t", client_ip=IP)
    with pytest.raises(UnknownAppError):
        service().admit_host_user("other", "t", client_ip=IP)


def test_anonymous_visitor_gets_the_anonymous_role() -> None:
    session = service().admit_anonymous(
        "code", "pk_right", "browser-1-5f0e2c7a-4b1d-4e8a-9c3f-2d6b", HOST, client_ip=IP
    )

    assert isinstance(session.caller, AnonymousCaller)
    assert session.caller.role == "guest"
    assert session.caller.role_ids == (GUEST,)


@pytest.mark.parametrize(
    ("app", "site_key", "session_id"),
    [
        (APP, "pk_wrong", "browser-1-5f0e2c7a-4b1d-4e8a-9c3f-2d6b"),
        (APP, "pk_right", ""),
        (APP, "pk_right", "x" * 31),
        (APP, "pk_right", "x" * 129),
        (replace(APP, anonymous_enabled=False), "pk_right", "browser-1-5f0e2c7a-4b1d-4e8a-9c3f-2d6b"),
    ],
)
def test_anonymous_visitor_is_refused(app: PublicApp, site_key: str, session_id: str) -> None:
    with pytest.raises(AnonymousAccessDeniedError):
        service(app=app).admit_anonymous("code", site_key, session_id, HOST, client_ip=IP)


@pytest.mark.parametrize("origin", ["https://evil.example", "https://host.example:8443", "null"])
def test_anonymous_visitor_from_another_site_is_refused(origin: str) -> None:
    with pytest.raises(OriginNotAllowedError):
        service().admit_anonymous("code", "pk_right", "browser-1-5f0e2c7a-4b1d-4e8a-9c3f-2d6b", origin, client_ip=IP)


def test_embed_settings_tell_the_widget_what_the_app_offers() -> None:
    settings = service().embed_settings("code")
    assert (settings.allowed_origins, settings.anonymous_enabled, settings.host_sign_in) == ((HOST,), True, True)

    closed = service(app=replace(APP, anonymous_role=None, jwks_url=None)).embed_settings("code")
    assert (closed.anonymous_enabled, closed.host_sign_in) == (False, False)

    static_key_app = replace(APP, jwks_url=None, signing_keys={"key_1": {"kty": "EC"}})
    assert service(app=static_key_app).embed_settings("code").host_sign_in is True

    console_embed = service().embed_settings("console-code")
    assert (console_embed.allow_same_origin, console_embed.console_sign_in) == (True, True)


def test_explicit_role_mapping_ignores_unmapped_colliding_app_role_names() -> None:
    explicit_app = replace(
        APP,
        jwks_url=None,
        signing_keys={"key_1": {"kty": "EC"}},
        role_match_mode=RoleMatchMode.EXPLICIT,
        role_mappings={"role_vip": CUSTOMER},
    )

    with pytest.raises(NoAllowedRoleError):
        service(app=explicit_app, roles=("guest", "customer")).admit_host_user("code", "t", client_ip=IP)

    session = service(app=explicit_app, roles=("guest", "role_vip")).admit_host_user("code", "t", client_ip=IP)
    assert isinstance(session.caller, EndUserCaller)
    assert (session.caller.roles, session.caller.role_ids) == (("customer",), (CUSTOMER,))


def test_standalone_public_admission_accepts_public_and_rejects_private() -> None:
    svc = service()
    assert svc.standalone_settings("pub-s").access_mode is StandaloneAccessMode.PUBLIC

    pub_session = svc.admit_standalone_public("pub-s", "visitor-1-5f0e2c7a-4b1d-4e8a-9c3f-2d6b", client_ip=IP)
    assert isinstance(pub_session.caller, AnonymousCaller)
    assert pub_session.caller.role == "guest"

    with pytest.raises(AnonymousAccessDeniedError):
        svc.admit_standalone_public("priv-s", "visitor-1-5f0e2c7a-4b1d-4e8a-9c3f-2d6b", client_ip=IP)
    with pytest.raises(UnknownAppError):
        svc.admit_standalone_public("missing", "visitor-1-5f0e2c7a-4b1d-4e8a-9c3f-2d6b", client_ip=IP)
