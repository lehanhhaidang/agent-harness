"""Tools attached to apps and what each role may do with them (spec P3-06)."""

from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from enums.approvals import ApprovalDecision
from enums.tool_policy import ToolApprover, ToolMode
from enums.tools import ToolSource
from models.base import IdMixin, TimestampMixin, TypeBase
from models.types import EnumText, JSONColumn, LongText, StringUUID

ATTACHED_TOOL_NAME_LENGTH = 64
SOURCE_ID_LENGTH = 64
DISPLAY_LABEL_LENGTH = 100


class AppToolAttachment(IdMixin, TimestampMixin, TypeBase):
    """Invariants: one row per app and tool name; `source_id` names the plugin, import, server, or app tool the
    admin attached, so another tool that later gets the same name is not used; `encrypted_settings` is ciphertext
    bound to (`workspace_id`, `id`)."""

    __tablename__ = "app_tool_attachments"
    __table_args__ = (UniqueConstraint("app_id", "tool"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"))
    tool: Mapped[str] = mapped_column(String(ATTACHED_TOOL_NAME_LENGTH))
    source: Mapped[ToolSource] = mapped_column(EnumText(ToolSource))
    source_id: Mapped[str] = mapped_column(String(SOURCE_ID_LENGTH))
    fingerprint: Mapped[str] = mapped_column(String(64))
    """Hash of the tool's definition when the admin last saved this row, to flag a later change."""
    enabled: Mapped[bool] = mapped_column(Boolean)
    approver: Mapped[ToolApprover] = mapped_column(EnumText(ToolApprover))
    encrypted_settings: Mapped[str | None] = mapped_column(LongText, nullable=True, default=None)
    display_label: Mapped[str | None] = mapped_column(String(DISPLAY_LABEL_LENGTH), default=None)
    timeout_seconds: Mapped[int | None] = mapped_column(Integer, default=None)
    calls_per_minute: Mapped[int | None] = mapped_column(Integer, default=None)
    approval_timeout_seconds: Mapped[int | None] = mapped_column(Integer, default=None)
    on_approval_timeout: Mapped[ApprovalDecision] = mapped_column(
        EnumText(ApprovalDecision), default=ApprovalDecision.REJECT, server_default=ApprovalDecision.REJECT.value
    )


class AppToolRoleMode(IdMixin, TimestampMixin, TypeBase):
    """What one role may do with an attached tool. A role without a row is blocked."""

    __tablename__ = "app_tool_role_modes"
    __table_args__ = (UniqueConstraint("attachment_id", "role_id"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    attachment_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("app_tool_attachments.id", ondelete="CASCADE"))
    role_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("app_roles.id", ondelete="CASCADE"), index=True)
    mode: Mapped[ToolMode] = mapped_column(EnumText(ToolMode))
    condition: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True, default=None)
