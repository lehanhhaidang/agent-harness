"""Workspaces, admin accounts, membership, and first-run setup state.

`accounts` is intentionally global (not scoped by workspace): one person can
belong to several workspaces. Membership and roles live in `workspace_members`.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from enums.accounts import AccountStatus, WorkspaceRole
from models.base import IdMixin, TimestampMixin, TypeBase
from models.column_lengths import NAME_LENGTH
from models.types import EnumText, StringUUID

EMAIL_LENGTH = 320


class Workspace(IdMixin, TimestampMixin, TypeBase):
    __tablename__ = "workspaces"

    name: Mapped[str] = mapped_column(String(NAME_LENGTH))


class Account(IdMixin, TimestampMixin, TypeBase):
    """An admin who signs in to the Admin UI.

    Invariant: `email` is stored normalized (trimmed, lower-case) and is unique.
    """

    __tablename__ = "accounts"

    email: Mapped[str] = mapped_column(String(EMAIL_LENGTH), unique=True)
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    password_hash: Mapped[str] = mapped_column(String(NAME_LENGTH))
    status: Mapped[AccountStatus] = mapped_column(EnumText(AccountStatus), default=AccountStatus.ACTIVE)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    session_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    """Raised by a password change; sessions issued under an older version end."""


class WorkspaceMember(IdMixin, TimestampMixin, TypeBase):
    """Membership of an account in a workspace, with its role."""

    __tablename__ = "workspace_members"
    __table_args__ = (UniqueConstraint("workspace_id", "account_id"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    account_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    role: Mapped[WorkspaceRole] = mapped_column(EnumText(WorkspaceRole))


SETUP_SINGLETON_KEY = "default"


class SetupState(IdMixin, TimestampMixin, TypeBase):
    """Records that first-run setup finished.

    Invariant: at most one row exists. The unique `singleton_key` (always `SETUP_SINGLETON_KEY`)
    makes a concurrent second setup fail at insert time.
    """

    __tablename__ = "setup_state"

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    singleton_key: Mapped[str] = mapped_column(String(16), unique=True, default=SETUP_SINGLETON_KEY)
