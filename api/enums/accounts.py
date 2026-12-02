"""Enums for admin accounts and workspace membership."""

from enum import StrEnum


class AccountStatus(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"


class WorkspaceRole(StrEnum):
    """Role of an admin account inside a workspace.

    `OWNER` is created by first-run setup and there is exactly one per workspace.
    `ADMIN` is added by the owner. More roles may be added later.
    """

    OWNER = "owner"
    ADMIN = "admin"
