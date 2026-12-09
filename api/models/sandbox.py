"""A workspace's choice of code sandbox (spec P3-05)."""

from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models.base import IdMixin, TimestampMixin, TypeBase
from models.types import StringUUID

SANDBOX_PROVIDER_LENGTH = 32


class CodeSandboxSetting(IdMixin, TimestampMixin, TypeBase):
    """At most one row per workspace; without one the suggested defaults apply. Credentials are in
    `tool_credentials`, so switching providers keeps them."""

    __tablename__ = "code_sandbox_settings"
    __table_args__ = (UniqueConstraint("workspace_id"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(SANDBOX_PROVIDER_LENGTH))
    timeout_seconds: Mapped[int] = mapped_column(Integer)
    memory_mb: Mapped[int] = mapped_column(Integer)
    output_chars: Mapped[int] = mapped_column(Integer)
    internet_access: Mapped[bool] = mapped_column(Boolean)
