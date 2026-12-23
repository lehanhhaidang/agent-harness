"""The system admin's view of every workspace."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from libs.caller import AdminCaller, WorkspaceId
from services.system.contracts import (
    OwnWorkspaceError,
    WorkspaceDirectory,
    WorkspaceNotFoundError,
    WorkspacePage,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SystemWorkspaceService:
    directory: WorkspaceDirectory
    clock: Callable[[], datetime]

    def list(self, search: str, limit: int, offset: int) -> WorkspacePage:
        return self.directory.list(search.strip(), limit, offset)

    def set_locked(self, caller: AdminCaller, workspace_id: WorkspaceId, *, locked: bool) -> None:
        """Lock or unlock. Nobody of a locked workspace can sign in, and its agents and workflows stop answering;
        nothing is deleted.

        Raises `OwnWorkspaceError` or `WorkspaceNotFoundError`.
        """
        if locked and workspace_id == caller.workspace_id:
            raise OwnWorkspaceError
        if not self.directory.set_locked(workspace_id, self.clock() if locked else None):
            raise WorkspaceNotFoundError
        logger.info(
            "Workspace %s %s by account %s", workspace_id, "locked" if locked else "unlocked", caller.account_id
        )
