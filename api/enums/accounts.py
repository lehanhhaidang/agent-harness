"""Enums for admin accounts and workspace membership."""

from enum import StrEnum


class AccountStatus(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"


class WorkspaceRole(StrEnum):
    """Role of an account inside a workspace.

    `OWNER` is created by first-run setup and there is exactly one per workspace.
    `ADMIN` is added by the owner and administers the workspace.
    `MEMBER` is added by the owner or an admin and may only chat on private standalone pages
    (spec P2-07); it never reaches the Admin UI.
    """

    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
