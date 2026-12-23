"""The one rule for a workspace the operator locked: nothing outside the Admin UI reaches it."""

from typing import Any

from sqlalchemy import ColumnElement, exists

from models import Workspace


def workspace_open(workspace_id: Any) -> ColumnElement[bool]:
    """A condition for statements that start work for a workspace: true unless it is locked."""
    return ~exists().where(Workspace.id == workspace_id, Workspace.locked_at.is_not(None))
