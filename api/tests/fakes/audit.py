"""Fakes of the audit log and the tool execution store."""

from dataclasses import dataclass, field

from enums.approvals import ToolExecutionStatus
from services.audit.contracts import NewAuditEvent
from services.chat.contracts import ToolOutcome
from services.tool_calls.ledger import Execution, ExecutionCall


@dataclass
class MemoryAudit:
    events: list[NewAuditEvent] = field(default_factory=list)

    def record(self, event: NewAuditEvent) -> None:
        self.events.append(event)


@dataclass
class MemoryExecutions:
    rows: dict[str, Execution] = field(default_factory=dict)
    log: list[str] = field(default_factory=list)

    def find(self, key: str) -> Execution | None:
        return self.rows.get(key)

    def begin(self, call: ExecutionCall) -> Execution | None:
        if call.key in self.rows:
            return self.rows[call.key]
        self.rows[call.key] = Execution(call.tool, call.arguments_hash, ToolExecutionStatus.STARTED, ToolOutcome())
        self.log.append("allowed")
        return None

    def finish(self, call: ExecutionCall, outcome: ToolOutcome) -> None:
        status = ToolExecutionStatus.FAILED if outcome.error_code else ToolExecutionStatus.SUCCEEDED
        self.rows[call.key] = Execution(call.tool, call.arguments_hash, status, outcome)
        self.log.append(status.value)

    def refuse(self, call: ExecutionCall, error_code: str) -> None:
        self.log.append(error_code)

    def outcome_unknown(self, call: ExecutionCall) -> None:
        self.log.append("outcome_unknown")
