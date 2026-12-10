"""Reading the audit log, and the events that belong to no store's own transaction."""

from dataclasses import dataclass

from domain.tools.calls import arguments_hash
from enums.audit import AuditAction, AuditActor
from libs.caller import AdminCaller
from services.audit.contracts import AuditEntry, AuditFilter, AuditLog, AuditReader, NewAuditEvent
from services.chat.contracts import RunRecord, ToolCallRecord

MAX_PAGE = 200
MAX_EXPORT = 10_000


@dataclass(frozen=True, slots=True)
class AuditService:
    """Owners and admins read the log; nobody changes it. Also implements the chat's `RefusalLog`."""

    log: AuditLog
    reader: AuditReader

    def search(self, caller: AdminCaller, wanted: AuditFilter, limit: int = 50) -> list[AuditEntry]:
        return self.reader.search(caller.workspace_id, wanted, max(1, min(limit, MAX_PAGE)))

    def export(self, caller: AdminCaller, wanted: AuditFilter) -> list[AuditEntry]:
        """The newest `MAX_EXPORT` matching events."""
        return self.reader.search(caller.workspace_id, wanted, MAX_EXPORT)

    def call_refused(self, run: RunRecord, call: ToolCallRecord) -> None:
        self.log.record(
            NewAuditEvent(
                workspace_id=run.owner.workspace_id,
                actor=AuditActor.MODEL,
                action=AuditAction.TOOL_CALL_REFUSED,
                app_id=run.owner.app_id,
                run_id=run.run_id,
                tool=call.tool,
                arguments=call.arguments,
                arguments_hash=arguments_hash(call.arguments),
                error_code=call.error_code,
                details={"call_id": call.call_id},
            )
        )
