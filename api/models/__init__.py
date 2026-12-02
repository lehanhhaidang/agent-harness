"""SQLAlchemy table mappings only.

Importing this package registers every table on `TypeBase.metadata`, which
Alembic uses for autogeneration.
"""

from models.accounts import Account, SetupState, Workspace, WorkspaceMember
from models.base import TypeBase

__all__ = ["Account", "SetupState", "TypeBase", "Workspace", "WorkspaceMember"]
