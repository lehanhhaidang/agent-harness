"""SQLAlchemy table mappings only.

Importing this package registers every table on `TypeBase.metadata`, which
Alembic uses for autogeneration.
"""

from models.accounts import Account, SetupState, Workspace, WorkspaceMember
from models.apps import App, AppRole, PromptVersion
from models.base import TypeBase
from models.chat import Conversation, Message
from models.end_users import EndUser
from models.providers import ProviderCredential

__all__ = [
    "Account",
    "App",
    "AppRole",
    "Conversation",
    "EndUser",
    "Message",
    "PromptVersion",
    "ProviderCredential",
    "SetupState",
    "TypeBase",
    "Workspace",
    "WorkspaceMember",
]
