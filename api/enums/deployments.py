"""Deployment surface kinds, access modes, and token inspection codes."""

from enum import StrEnum


class DeploymentKind(StrEnum):
    WIDGET = "widget"
    CONSOLE = "console"
    STANDALONE = "standalone"
    API = "api"
    CHANNEL = "channel"
    """A messaging platform bot bound to one workspace channel connection (specs P4-08, P4-12)."""
    APP_TOOL = "app_tool"
    """Hidden channel through which another app calls this one as a tool (spec P3-04); never listed or edited."""
    PLAYGROUND = "playground"
    """Hidden channel where admins chat with a role's draft prompt (spec UI-02); one per app, never listed or edited."""
    WORKFLOW = "workflow"
    """Hidden channel through which workflows run the agent (spec P4-05, item 5); one per app, never listed or edited.
    Nobody chats there, so approvals go to admins."""
    EVALUATION = "evaluation"
    """Hidden channel through which evaluations ask the agent (spec P7-02); one per app, never listed or edited."""


HIDDEN_DEPLOYMENT_KINDS = (
    DeploymentKind.APP_TOOL,
    DeploymentKind.PLAYGROUND,
    DeploymentKind.WORKFLOW,
    DeploymentKind.EVALUATION,
)
"""Deployments the platform makes for itself; admins never see or edit them."""


class StandaloneAccessMode(StrEnum):
    PUBLIC = "public"
    PRIVATE = "private"


class ApiKeyIdentityMode(StrEnum):
    """Who an API key's caller is: the server itself (optionally naming its own user), or a verified user token."""

    SERVER_KEY = "server_key"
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
    JWKS_BLOCKED = "jwks_blocked"
    """The address is private, or its port or plain http is not allowed. Says nothing about what is there."""
    INVALID_SIGNATURE = "invalid_signature"
    EXPIRED = "expired"
    WRONG_ISSUER = "wrong_issuer"
    WRONG_AUDIENCE = "wrong_audience"
    MISSING_SUBJECT = "missing_subject"
