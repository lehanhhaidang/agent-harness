"""Admit end users (host-signed JWT) and anonymous visitors (public site key) to a widget deployment."""

import hmac
from dataclasses import dataclass

from domain.deployments.roles import resolve_roles
from enums.deployments import StandaloneAccessMode
from libs.caller import AnonymousCaller, ChatCaller, EndUserCaller
from services.widget.contracts import (
    AnonymousAccessDeniedError,
    EmbedSettings,
    EndUserStore,
    HostAuthNotConfiguredError,
    HostTokenVerifier,
    NoAllowedRoleError,
    OriginNotAllowedError,
    PublicApp,
    PublicAppDirectory,
    SessionStartGate,
    StandaloneSettings,
    UnknownAppError,
    WidgetSession,
    WidgetTokenCodec,
)

ANONYMOUS_SUBJECT_PREFIX = "anonymous:"
# A visitor's session id unlocks their past conversations, so it must be long enough to be unguessable.
# The widget and the standalone page send `crypto.randomUUID()` (36 characters).
MIN_SESSION_ID_LENGTH = 32
MAX_SESSION_ID_LENGTH = 128


@dataclass(frozen=True, slots=True)
class WidgetAdmissionService:
    """Invariants:
    - End-user identity and roles come only from a verified host token, never from the request body.
    - An end user gets only roles defined on the app; with none, admission fails.
    - Anonymous visitors need anonymous access on, the current site key, and a host page origin on the
      deployment's allowlist, and always get the deployment's anonymous role.
    """

    directory: PublicAppDirectory
    end_users: EndUserStore
    host_tokens: HostTokenVerifier
    widget_tokens: WidgetTokenCodec
    token_ttl: int
    gate: SessionStartGate

    def admit_host_user(self, app_code: str, host_token: str, *, client_ip: str) -> WidgetSession:
        """Raises `UnknownAppError`, `RateLimitedError`, `HostAuthNotConfiguredError`, `InvalidHostTokenError`,
        or `NoAllowedRoleError`."""
        app = self._app(app_code)
        self.gate.check_session_start(app.workspace_id, app.deployment_id, client_ip)
        if not app.has_host_auth:
            raise HostAuthNotConfiguredError
        claims = self.host_tokens.verify(host_token, app)
        resolved = resolve_roles(
            claims.roles,
            mode=app.role_match_mode,
            app_roles=app.role_ids,
            explicit_mappings=app.role_mappings,
        )
        if not resolved.role_ids:
            raise NoAllowedRoleError
        end_user_id = self.end_users.upsert(app, claims.subject, is_anonymous=False)
        caller = EndUserCaller(
            workspace_id=app.workspace_id,
            app_id=app.app_id,
            deployment_id=app.deployment_id,
            end_user_id=end_user_id,
            roles=resolved.role_names,
            role_ids=resolved.role_ids,
            attributes={"id": claims.subject, **claims.attributes},
        )
        return self._session(caller)

    def embed_settings(self, app_code: str) -> EmbedSettings:
        """Raises `UnknownAppError`."""
        settings = self.directory.find_embed_by_code(app_code)
        if settings is None:
            raise UnknownAppError
        return settings

    def standalone_settings(self, code: str) -> StandaloneSettings:
        """Public metadata for `/s/{code}`. Raises `UnknownAppError`."""
        found = self.directory.find_standalone_by_code(code)
        if found is None:
            raise UnknownAppError
        return StandaloneSettings(
            app_name=found.app_name,
            deployment_name=found.deployment_name,
            access_mode=found.access_mode,
            history_enabled=found.history_enabled,
            appearance=found.appearance,
        )

    def admit_standalone_public(self, code: str, session_id: str, *, client_ip: str) -> WidgetSession:
        """Admit a visitor to a `public` standalone page. Raises `UnknownAppError` or `AnonymousAccessDeniedError`."""
        found = self.directory.find_standalone_by_code(code)
        if found is None:
            raise UnknownAppError
        self.gate.check_session_start(found.workspace_id, found.deployment_id, client_ip)
        valid_session = MIN_SESSION_ID_LENGTH <= len(session_id) <= MAX_SESSION_ID_LENGTH
        if (
            found.access_mode is not StandaloneAccessMode.PUBLIC
            or not found.anonymous_role
            or found.anonymous_role_id is None
            or not valid_session
        ):
            raise AnonymousAccessDeniedError
        end_user_id = self.end_users.upsert(found, ANONYMOUS_SUBJECT_PREFIX + session_id, is_anonymous=True)
        caller = AnonymousCaller(
            workspace_id=found.workspace_id,
            app_id=found.app_id,
            deployment_id=found.deployment_id,
            end_user_id=end_user_id,
            role=found.anonymous_role,
            role_id=found.anonymous_role_id,
        )
        return self._session(caller)

    def admit_anonymous(
        self, app_code: str, site_key: str, session_id: str, origin: str, *, client_ip: str
    ) -> WidgetSession:
        """Admit an anonymous visitor. Raises `OriginNotAllowedError` or `AnonymousAccessDeniedError`.

        `session_id` is a random id the widget keeps in the visitor's browser. `origin` is the host
        page's origin as the browser reported it to the widget; with the page's `frame-ancestors`
        policy it keeps the public site key from working on other sites' embeds.
        """
        app = self._app(app_code)
        self.gate.check_session_start(app.workspace_id, app.deployment_id, client_ip)
        if origin not in app.allowed_origins:
            raise OriginNotAllowedError
        key_ok = bool(app.site_key) and hmac.compare_digest(site_key.encode(), app.site_key.encode())
        valid_session = MIN_SESSION_ID_LENGTH <= len(session_id) <= MAX_SESSION_ID_LENGTH
        role_id = app.role_ids.get(app.anonymous_role) if app.anonymous_role else None
        if not (app.anonymous_enabled and app.anonymous_role and role_id and key_ok and valid_session):
            raise AnonymousAccessDeniedError
        end_user_id = self.end_users.upsert(app, ANONYMOUS_SUBJECT_PREFIX + session_id, is_anonymous=True)
        caller = AnonymousCaller(
            workspace_id=app.workspace_id,
            app_id=app.app_id,
            deployment_id=app.deployment_id,
            end_user_id=end_user_id,
            role=app.anonymous_role,
            role_id=role_id,
        )
        return self._session(caller)

    def admit_token(self, widget_token: str) -> ChatCaller:
        """Turn a widget token into the caller. Raises `InvalidWidgetTokenError`."""
        return self.widget_tokens.decode(widget_token)

    def _app(self, app_code: str) -> PublicApp:
        app = self.directory.find_by_code(app_code)
        if app is None:
            raise UnknownAppError
        return app

    def _session(self, caller: ChatCaller) -> WidgetSession:
        return WidgetSession(token=self.widget_tokens.issue(caller), expires_in=self.token_ttl, caller=caller)
