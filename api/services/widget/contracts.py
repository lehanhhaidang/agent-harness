"""Records, ports, and errors of widget admission."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from libs.caller import AppId, ChatCaller, DeploymentId, EndUserId, RoleId, WorkspaceId

# ---------- records ----------


@dataclass(frozen=True, slots=True)
class PublicApp:
    """What admission needs to know about an enabled widget deployment, found by its public code."""

    workspace_id: WorkspaceId
    app_id: AppId
    deployment_id: DeploymentId
    site_key: str
    role_ids: Mapping[str, RoleId]
    """Roles defined on the app, name to ID, in creation order."""
    anonymous_enabled: bool
    anonymous_role: str | None
    jwt_issuer: str | None
    jwt_audience: str | None
    jwks_url: str | None
    roles_claim: str
    allowed_origins: tuple[str, ...] = ()
    """Host page origins that may embed the widget (`scheme://host[:port]`)."""


@dataclass(frozen=True, slots=True)
class HostClaims:
    """Claims from a verified host token."""

    subject: str
    roles: tuple[str, ...]
    """Values of the deployment's roles claim, in the host's order; unknown roles included."""
    attributes: Mapping[str, str]
    """Other string claims exposed to prompt templates (`name`, `email`)."""


@dataclass(frozen=True, slots=True)
class EmbedSettings:
    """Public facts the widget needs before admission. None of them is secret."""

    allowed_origins: tuple[str, ...]
    anonymous_enabled: bool
    host_sign_in: bool


@dataclass(frozen=True, slots=True)
class WidgetSession:
    token: str
    expires_in: int
    caller: ChatCaller


# ---------- errors ----------


class WidgetError(Exception):
    """Base error of widget admission. `message` is safe to show to the visitor."""

    message = "The chat is not available."


class UnknownAppError(WidgetError):
    message = "This chat app does not exist."


class AnonymousAccessDeniedError(WidgetError):
    message = "This chat requires signing in on the host site."


class OriginNotAllowedError(WidgetError):
    message = "This chat cannot be used on this site."


class InvalidHostTokenError(WidgetError):
    message = "The sign-in token from the host site is invalid or expired."


class NoAllowedRoleError(WidgetError):
    message = "Your account has no role that may use this chat."


class InvalidWidgetTokenError(WidgetError):
    message = "The chat session has expired. Reload the page."


class HostAuthNotConfiguredError(WidgetError):
    message = "This chat app is not set up for signed-in users."


# ---------- ports ----------


class PublicAppDirectory(Protocol):
    def find_by_code(self, app_code: str) -> PublicApp | None:
        """Return the enabled `widget` deployment with `code == app_code`, or None."""
        ...


class EndUserStore(Protocol):
    def upsert(self, app: PublicApp, subject: str, is_anonymous: bool) -> EndUserId:
        """Return the end user for (workspace, deployment, subject), creating it on first sight.

        Concurrency: a unique (workspace_id, deployment_id, subject) constraint makes concurrent
        first sights return one row.
        """
        ...


class HostTokenVerifier(Protocol):
    def verify(self, token: str, app: PublicApp) -> HostClaims:
        """Verify an ES256 host token against the deployment's JWKS, issuer, and audience.

        Raises `InvalidHostTokenError`; the algorithm is pinned and the token header is not trusted.
        """
        ...


class WidgetTokenCodec(Protocol):
    def issue(self, caller: ChatCaller) -> str: ...

    def decode(self, token: str) -> ChatCaller:
        """Raises `InvalidWidgetTokenError` for an expired, tampered, or malformed token."""
        ...
