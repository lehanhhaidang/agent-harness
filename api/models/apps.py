"""Chat apps, their deployments, end-user roles, and immutable prompt versions.

An app defines what the assistant is: its roles, prompts, model, and knowledge
bases. A deployment defines one surface through which callers reach the app
(for example an embedded widget, the Admin UI console, a standalone page, or
the headless API), with its own admission and origin rules.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, column, true
from sqlalchemy.orm import Mapped, mapped_column

from enums.deployments import ApiKeyIdentityMode, DeploymentKind, RoleMatchMode
from models.base import IdMixin, TimestampMixin, TypeBase
from models.types import EnumText, JSONColumn, LongText, StringUUID

NAME_LENGTH = 255
LABEL_LENGTH = 128
EXTERNAL_ROLE_LENGTH = 128
CODE_LENGTH = 64
ROLE_LENGTH = 64
MODEL_LENGTH = 200
URL_LENGTH = 2048
API_KEY_PREFIX_LENGTH = 16
SHA256_HEX_LENGTH = 64


class App(IdMixin, TimestampMixin, TypeBase):
    """An assistant configuration owned by a workspace."""

    __tablename__ = "apps"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    model_provider: Mapped[str | None] = mapped_column(String(CODE_LENGTH), default=None)
    model_name: Mapped[str | None] = mapped_column(String(MODEL_LENGTH), default=None)
    max_tool_calls: Mapped[int | None] = mapped_column(Integer, default=None)
    """Tool calls one run may make; None uses the operator's ceiling."""
    show_tool_activity: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    """Whether the chat shows end users which tools an answer used."""
    managed: Mapped[str | None] = mapped_column(String(32), default=None)
    """Set on apps the harness creates and keeps up to date (`setup_agent`, spec P4-03): never listed or edited."""
    managed_version: Mapped[str | None] = mapped_column(String(64), default=None)
    """The shipped version a managed app was last brought to."""
    workflow_id: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("workflows.id", ondelete="CASCADE"), default=None, index=True
    )
    """For an agent defined in a workflow node (`managed = "workflow_agent"`): its workflow; deleted with it."""
    workflow_node: Mapped[str | None] = mapped_column(String(40), default=None)
    """The key of the node that defines it."""


class AppRole(IdMixin, TimestampMixin, TypeBase):
    """An end-user role of an app, with an optional model override and its prompt draft.

    `published_version` is None until the role's prompt is published for the first time.
    """

    __tablename__ = "app_roles"
    __table_args__ = (UniqueConstraint("app_id", "name"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(ROLE_LENGTH))
    model_provider: Mapped[str | None] = mapped_column(String(CODE_LENGTH), default=None)
    model_name: Mapped[str | None] = mapped_column(String(MODEL_LENGTH), default=None)
    draft_prompt: Mapped[str] = mapped_column(LongText, default="")
    published_version: Mapped[int | None] = mapped_column(Integer, default=None)


class Deployment(IdMixin, TimestampMixin, TypeBase):
    """One way callers reach an app.

    Invariants: `code` is globally unique; `site_key` is unique when set (`widget` deployments);
    `anonymous_role_id` points at an `app_roles` row of the same app.
    """

    __tablename__ = "deployments"
    __table_args__ = (
        Index("ix_deployments_workspace_app", "workspace_id", "app_id"),
        Index(
            "uq_deployments_workspace_app_console",
            "workspace_id",
            "app_id",
            unique=True,
            postgresql_where=column("kind") == "console",
        ),
        Index(
            "uq_deployments_workspace_active_console",
            "workspace_id",
            unique=True,
            postgresql_where=(column("kind") == "console") & column("enabled").is_(True),
        ),
        Index(
            "uq_deployments_app_playground",
            "app_id",
            unique=True,
            postgresql_where=column("kind") == "playground",
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"))
    kind: Mapped[DeploymentKind] = mapped_column(EnumText(DeploymentKind))
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    code: Mapped[str] = mapped_column(String(CODE_LENGTH), unique=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    site_key: Mapped[str | None] = mapped_column(String(CODE_LENGTH), unique=True, default=None)
    allowed_origins: Mapped[list[str]] = mapped_column(JSONColumn, default_factory=list)
    anonymous_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    anonymous_role_id: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("app_roles.id", ondelete="RESTRICT"), default=None, index=True
    )
    jwt_issuer: Mapped[str | None] = mapped_column(String(URL_LENGTH), default=None)
    jwt_audience: Mapped[str | None] = mapped_column(String(URL_LENGTH), default=None)
    jwks_url: Mapped[str | None] = mapped_column(String(URL_LENGTH), default=None)
    roles_claim: Mapped[str] = mapped_column(String(NAME_LENGTH), default="roles")
    role_match_mode: Mapped[RoleMatchMode] = mapped_column(EnumText(RoleMatchMode), default=RoleMatchMode.DIRECT)
    history_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    rate_limits: Mapped[dict[str, int]] = mapped_column(JSONColumn, default_factory=dict)
    """Saved per-deployment rate limits by name; a missing name means the suggested default."""
    appearance: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict)
    """Saved visual customization for widget and standalone deployments."""


class DeploymentSigningKey(IdMixin, TimestampMixin, TypeBase):
    """A public ES256 (P-256) JWK trusted to verify host tokens on one deployment.

    Invariants: `public_jwk` never contains private key material; `kid` and `jwk_thumbprint`
    (RFC 7638 SHA-256) are each unique within `(workspace_id, deployment_id)`.
    """

    __tablename__ = "deployment_signing_keys"
    __table_args__ = (
        UniqueConstraint("workspace_id", "deployment_id", "kid"),
        UniqueConstraint("workspace_id", "deployment_id", "jwk_thumbprint"),
    )

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"))
    deployment_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("deployments.id", ondelete="CASCADE"))
    kid: Mapped[str] = mapped_column(String(CODE_LENGTH))
    label: Mapped[str] = mapped_column(String(LABEL_LENGTH))
    jwk_thumbprint: Mapped[str] = mapped_column(String(CODE_LENGTH))
    public_jwk: Mapped[dict[str, str]] = mapped_column(JSONColumn)


class DeploymentRoleMapping(IdMixin, TimestampMixin, TypeBase):
    """Explicit translation from a normalized external claim value to an app role on one deployment."""

    __tablename__ = "deployment_role_mappings"
    __table_args__ = (UniqueConstraint("workspace_id", "deployment_id", "external_role"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"))
    deployment_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("deployments.id", ondelete="CASCADE"))
    external_role: Mapped[str] = mapped_column(String(EXTERNAL_ROLE_LENGTH))
    role_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("app_roles.id", ondelete="CASCADE"), index=True)


class DeploymentApiKey(IdMixin, TimestampMixin, TypeBase):
    """A secret key for the headless `/v1` API of one `api` deployment.

    Invariants: the secret itself is never stored, only `key_prefix` (shown to the admin) and the SHA-256 hex
    digest `key_hash`; revoking a key deletes its row, so it fails on the next request.
    """

    __tablename__ = "deployment_api_keys"

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"))
    deployment_id: Mapped[UUID] = mapped_column(
        StringUUID, ForeignKey("deployments.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(LABEL_LENGTH))
    identity_mode: Mapped[ApiKeyIdentityMode] = mapped_column(EnumText(ApiKeyIdentityMode))
    key_prefix: Mapped[str] = mapped_column(String(API_KEY_PREFIX_LENGTH))
    key_hash: Mapped[str] = mapped_column(String(SHA256_HEX_LENGTH), unique=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class DeploymentApiKeyRole(IdMixin, TimestampMixin, TypeBase):
    """An app role bound to a `fixed_roles` API key."""

    __tablename__ = "deployment_api_key_roles"
    __table_args__ = (UniqueConstraint("api_key_id", "role_id"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    api_key_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("deployment_api_keys.id", ondelete="CASCADE"))
    role_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("app_roles.id", ondelete="CASCADE"), index=True)


class PromptVersion(IdMixin, TimestampMixin, TypeBase):
    """An immutable published prompt. Versions of a role are numbered 1, 2, 3, … without gaps."""

    __tablename__ = "prompt_versions"
    __table_args__ = (UniqueConstraint("role_id", "version"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    role_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("app_roles.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(LongText)
    published_by: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("accounts.id", ondelete="SET NULL"), default=None
    )
