"""Deployment surface kinds, role-matching modes, and token inspection codes."""

from enum import StrEnum


class DeploymentKind(StrEnum):
    WIDGET = "widget"
    CONSOLE = "console"
    STANDALONE = "standalone"
    API = "api"
    APP_TOOL = "app_tool"
    """Hidden channel through which another app calls this one as a tool (spec P3-04); never listed or edited."""
    PLAYGROUND = "playground"
    """Hidden channel where admins chat with a role's draft prompt (spec UI-02); one per app, never listed or edited."""
    WORKFLOW = "workflow"
    """Hidden channel through which workflows run the agent (spec P4-05, item 5); one per app, never listed or edited.
    Nobody chats there, so approvals go to admins."""


HIDDEN_DEPLOYMENT_KINDS = (DeploymentKind.APP_TOOL, DeploymentKind.PLAYGROUND, DeploymentKind.WORKFLOW)
"""Deployments the platform makes for itself; admins never see or edit them."""


class RoleMatchMode(StrEnum):
    DIRECT = "direct"
    EXPLICIT = "explicit"


class StandaloneAccessMode(StrEnum):
    PUBLIC = "public"
    PRIVATE = "private"


class ApiKeyIdentityMode(StrEnum):
    """How an API key's caller gets their roles: bound on the key, or from a verified user token."""

    FIXED_ROLES = "fixed_roles"
    VERIFIED_USER = "verified_user"


class KeySource(StrEnum):
    SIGNING_KEY = "signing_key"
    JWKS_URL = "jwks_url"


class TokenFailureReason(StrEnum):
    MALFORMED_TOKEN = "malformed_token"
    HOST_AUTH_NOT_CONFIGURED = "host_auth_not_configured"
    WRONG_ALGORITHM = "wrong_algorithm"
    MISSING_KID = "missing_kid"
    UNKNOWN_KID = "unknown_kid"
    JWKS_UNREACHABLE = "jwks_unreachable"
    INVALID_SIGNATURE = "invalid_signature"
    EXPIRED = "expired"
    WRONG_ISSUER = "wrong_issuer"
    WRONG_AUDIENCE = "wrong_audience"
    MISSING_SUBJECT = "missing_subject"
    NO_ALLOWED_ROLE = "no_allowed_role"
