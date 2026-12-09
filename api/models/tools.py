"""Tool plugin credentials, one row per workspace and plugin (spec P3-02)."""

from uuid import UUID

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models.base import IdMixin, TimestampMixin, TypeBase
from models.types import LongText, StringUUID

TOOL_PLUGIN_NAME_LENGTH = 64


class ToolCredential(IdMixin, TimestampMixin, TypeBase):
    """Invariant: `encrypted_values` is ciphertext bound to (`workspace_id`, `plugin`); never plaintext."""

    __tablename__ = "tool_credentials"
    __table_args__ = (UniqueConstraint("workspace_id", "plugin"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    plugin: Mapped[str] = mapped_column(String(TOOL_PLUGIN_NAME_LENGTH))
    encrypted_values: Mapped[str] = mapped_column(LongText)
