"""Widget admission rules with fake ports."""

from dataclasses import replace
from uuid import uuid4

import pytest

from enums.deployments import StandaloneAccessMode
from libs.caller import AnonymousCaller, AppId, ChatCaller, DeploymentId, EndUserCaller, EndUserId, WorkspaceId
from services.widget.admission import WidgetAdmissionService
from services.widget.contracts import (
    AnonymousAccessDeniedError,
    EmbedSettings,
    EndUserTarget,
    HostAuthNotConfiguredError,
    HostClaims,
    OriginNotAllowedError,
    PublicApp,
    StandaloneInfo,
    UnknownAppError,
)
from tests.fakes.rate_limits import OpenGate

APP = PublicApp(
    workspace_id=WorkspaceId(uuid4()),
    app_id=AppId(uuid4()),
    deployment_id=DeploymentId(uuid4()),
    site_key="pk_right",
    anonymous_enabled=True,
    jwt_issuer=None,
    jwt_audience=None,
    jwks_url="https://host.example/jwks.json",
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
            anonymous_enabled=self.app.anonymous_enabled,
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


def service(app: PublicApp = APP) -> WidgetAdmissionService:
    claims = HostClaims(subject="user-1", attributes={"name": "An"})
    return WidgetAdmissionService(
        directory=Directory(app),
        end_users=EndUsers(),
        host_tokens=HostTokens(claims),
        widget_tokens=Tokens(),
        token_ttl=60,
        gate=OpenGate(),
    )


def test_host_user_is_admitted_with_the_verified_claims() -> None:
    session = service().admit_host_user("code", "t", client_ip=IP)

    assert isinstance(session.caller, EndUserCaller)
    assert session.caller.deployment_id == APP.deployment_id
    assert session.caller.attributes == {"id": "user-1", "name": "An"}


def test_host_user_without_host_auth_is_refused() -> None:
    with pytest.raises(HostAuthNotConfiguredError):
        service(app=replace(APP, jwks_url=None)).admit_host_user("code", "t", client_ip=IP)
    with pytest.raises(UnknownAppError):
        service().admit_host_user("other", "t", client_ip=IP)


def test_anonymous_visitor_is_admitted() -> None:
    session = service().admit_anonymous(
        "code", "pk_right", "browser-1-5f0e2c7a-4b1d-4e8a-9c3f-2d6b", HOST, client_ip=IP
    )

    assert isinstance(session.caller, AnonymousCaller)
    assert session.caller.deployment_id == APP.deployment_id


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

    closed = service(app=replace(APP, anonymous_enabled=False, jwks_url=None)).embed_settings("code")
    assert (closed.anonymous_enabled, closed.host_sign_in) == (False, False)

    static_key_app = replace(APP, jwks_url=None, signing_keys={"key_1": {"kty": "EC"}})
    assert service(app=static_key_app).embed_settings("code").host_sign_in is True

    console_embed = service().embed_settings("console-code")
    assert (console_embed.allow_same_origin, console_embed.console_sign_in) == (True, True)


def test_standalone_public_admission_accepts_public_and_rejects_private() -> None:
    svc = service()
    assert svc.standalone_settings("pub-s").access_mode is StandaloneAccessMode.PUBLIC

    pub_session = svc.admit_standalone_public("pub-s", "visitor-1-5f0e2c7a-4b1d-4e8a-9c3f-2d6b", client_ip=IP)
    assert isinstance(pub_session.caller, AnonymousCaller)

    with pytest.raises(AnonymousAccessDeniedError):
        svc.admit_standalone_public("priv-s", "visitor-1-5f0e2c7a-4b1d-4e8a-9c3f-2d6b", client_ip=IP)
    with pytest.raises(UnknownAppError):
        svc.admit_standalone_public("missing", "visitor-1-5f0e2c7a-4b1d-4e8a-9c3f-2d6b", client_ip=IP)
