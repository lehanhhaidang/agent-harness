"""Chat apps, their deployments, and immutable prompt versions.

An app defines what the assistant is: its prompt, model, tools, and knowledge
bases. A deployment defines one surface through which callers reach the app
(for example an embedded widget, the Admin UI console, a standalone page, or
the headless API), with its own admission and origin rules.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, column, true
from sqlalchemy.orm import Mapped, mapped_column

from enums.deployments import ApiKeyIdentityMode, DeploymentKind
from models.base import IdMixin, TimestampMixin, TypeBase
from models.column_lengths import CODE_LENGTH, HASH_LENGTH, MODEL_LENGTH, NAME_LENGTH, URL_LENGTH
from models.types import EnumText, JSONColumn, LongText, StringUUID

LABEL_LENGTH = 128
API_KEY_PREFIX_LENGTH = 16
SHA256_HEX_LENGTH = HASH_LENGTH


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
    memory_tokens: Mapped[int] = mapped_column(Integer, default=32_000, server_default="32000")
    """The most tokens of earlier conversation one prompt carries."""
    summarize_history: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    """Whether the older part of a long conversation is summarized instead of only left out."""
    show_tool_activity: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    """Whether the chat shows end users which tools an answer used."""
    draft_prompt: Mapped[str] = mapped_column(LongText, default="")
    published_version: Mapped[int | None] = mapped_column(Integer, default=None)
    """None until the prompt is published for the first time."""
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


class Deployment(IdMixin, TimestampMixin, TypeBase):
    """One way callers reach an app.

    Invariants: `code` is globally unique; `site_key` is unique when set (`widget` deployments).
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
        Index(
            "uq_deployments_connection_id",
            "connection_id",
            unique=True,
            postgresql_where=column("connection_id").is_not(None),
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
    jwt_issuer: Mapped[str | None] = mapped_column(String(URL_LENGTH), default=None)
    jwt_audience: Mapped[str | None] = mapped_column(String(URL_LENGTH), default=None)
    jwks_url: Mapped[str | None] = mapped_column(String(URL_LENGTH), default=None)
    history_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    rate_limits: Mapped[dict[str, int]] = mapped_column(JSONColumn, default_factory=dict)
    """Saved per-deployment rate limits by name; a missing name means the suggested default."""
    appearance: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict)
    """Saved visual customization for widget and standalone deployments."""
    connection_id: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("channel_connections.id", ondelete="RESTRICT"), default=None
    )
    """For `channel` deployments: the workspace channel connection this deployment receives through."""
    channel_settings: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default_factory=dict)
    """Saved channel-specific receive mode, access policy, allowlist, and live connection state."""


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


class PromptVersion(IdMixin, TimestampMixin, TypeBase):
    """An immutable published prompt. Versions of an app are numbered 1, 2, 3, … without gaps."""

    __tablename__ = "prompt_versions"
    __table_args__ = (UniqueConstraint("app_id", "version"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(LongText)
    published_by: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("accounts.id", ondelete="SET NULL"), default=None
    )
