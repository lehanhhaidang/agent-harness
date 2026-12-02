"""Chat apps, their end-user roles, and immutable prompt versions.

An app is one embeddable chatbot. Each app defines the end-user roles its host
issues in the JWT (plus the role anonymous visitors get), and each role has its
own prompt: an editable draft and a pointer to the published version.
"""

from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models.base import IdMixin, TimestampMixin, TypeBase
from models.types import JSONColumn, LongText, StringUUID

NAME_LENGTH = 255
CODE_LENGTH = 64
ROLE_LENGTH = 64
MODEL_LENGTH = 200
URL_LENGTH = 2048


class App(IdMixin, TimestampMixin, TypeBase):
    """Invariants: `app_code` and `site_key` are unique and random; `allowed_origins` is a list of origins."""

    __tablename__ = "apps"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    app_code: Mapped[str] = mapped_column(String(CODE_LENGTH), unique=True)
    site_key: Mapped[str] = mapped_column(String(CODE_LENGTH), unique=True)
    allowed_origins: Mapped[list[str]] = mapped_column(JSONColumn, default_factory=list)
    model_provider: Mapped[str | None] = mapped_column(String(CODE_LENGTH), default=None)
    model_name: Mapped[str | None] = mapped_column(String(MODEL_LENGTH), default=None)
    anonymous_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    anonymous_role: Mapped[str | None] = mapped_column(String(ROLE_LENGTH), default=None)
    jwt_issuer: Mapped[str | None] = mapped_column(String(URL_LENGTH), default=None)
    jwt_audience: Mapped[str | None] = mapped_column(String(URL_LENGTH), default=None)
    jwks_url: Mapped[str | None] = mapped_column(String(URL_LENGTH), default=None)
    roles_claim: Mapped[str] = mapped_column(String(ROLE_LENGTH), default="roles")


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
