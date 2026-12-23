"""What a workspace uses and may use. The limits themselves are enforced where rows are created."""

import logging
from dataclasses import dataclass

from libs.caller import AdminCaller, WorkspaceId
from services.quotas.contracts import QuotaDefaults, QuotaStore, WorkspaceQuotas, WorkspaceUsage
from services.system.contracts import WorkspaceNotFoundError

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class QuotaReport:
    usage: WorkspaceUsage
    limits: QuotaDefaults
    """In force. 0: no limit."""
    own: WorkspaceQuotas
    defaults: QuotaDefaults


@dataclass(frozen=True, slots=True)
class QuotaService:
    store: QuotaStore

    def mine(self, caller: AdminCaller) -> QuotaReport:
        return self._report(caller.workspace_id)

    # ---------- the system admin ----------

    def workspace(self, workspace_id: WorkspaceId) -> QuotaReport:
        """Raises `WorkspaceNotFoundError`."""
        if self.store.workspace_name(workspace_id) is None:
            raise WorkspaceNotFoundError
        return self._report(workspace_id)

    def save(self, caller: AdminCaller, workspace_id: WorkspaceId, quotas: WorkspaceQuotas) -> QuotaReport:
        """A lower limit removes nothing; it only stops additions. Raises `WorkspaceNotFoundError`."""
        if self.store.workspace_name(workspace_id) is None:
            raise WorkspaceNotFoundError
        self.store.save(workspace_id, quotas)
        logger.info("Limits of workspace %s set by %s", workspace_id, caller.account_id)
        return self._report(workspace_id)

    def _report(self, workspace_id: WorkspaceId) -> QuotaReport:
        defaults, own = self.store.defaults(), self.store.own(workspace_id)
        return QuotaReport(self.store.usage(workspace_id), own.over(defaults), own, defaults)
