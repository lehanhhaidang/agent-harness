"""SQL implementation of `ExecutionStore`. Every write and its audit event share one transaction."""

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.approvals import ToolExecutionStatus
from enums.audit import AuditAction, AuditActor
from libs.clock import utcnow
from models import AuditEvent, ToolExecution
from repositories.audit.audit_repository import audit_row
from repositories.chat.chat_repository import source_json, source_record
from services.audit.contracts import NewAuditEvent
from services.chat.contracts import ToolOutcome
from services.tool_calls.ledger import Execution, ExecutionCall


class SqlExecutionStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def find(self, key: str) -> Execution | None:
        with self._sessions() as session:
            row = session.scalar(select(ToolExecution).where(ToolExecution.key == key))
            return None if row is None else _execution(row)

    def begin(self, call: ExecutionCall) -> Execution | None:
        row = ToolExecution(
            workspace_id=call.owner.workspace_id,
            run_id=call.run_id,
            key=call.key,
            tool=call.tool,
            arguments_hash=call.arguments_hash,
        )
        try:
            with self._sessions.begin() as session:
                session.add(row)
                session.flush()
                session.add(_event(call, AuditAction.TOOL_CALL_ALLOWED))
        except IntegrityError:
            earlier = self.find(call.key)
            if earlier is None:
                raise
            return earlier
        return None

    def finish(self, call: ExecutionCall, outcome: ToolOutcome) -> None:
        failed = outcome.error_code is not None
        with self._sessions.begin() as session:
            session.execute(
                update(ToolExecution)
                .where(ToolExecution.key == call.key)
                .values(
                    status=ToolExecutionStatus.FAILED if failed else ToolExecutionStatus.SUCCEEDED,
                    result=outcome.text,
                    error_code=outcome.error_code,
                    sources=[source_json(source) for source in outcome.sources],
                    updated_at=utcnow(),
                )
            )
            action = AuditAction.TOOL_CALL_FAILED if failed else AuditAction.TOOL_CALL_SUCCEEDED
            session.add(_event(call, action, outcome.error_code))

    def refuse(self, call: ExecutionCall, error_code: str) -> None:
        with self._sessions.begin() as session:
            session.add(_event(call, AuditAction.TOOL_CALL_REFUSED, error_code))

    def outcome_unknown(self, call: ExecutionCall) -> None:
        with self._sessions.begin() as session:
            session.add(_event(call, AuditAction.TOOL_CALL_OUTCOME_UNKNOWN, "tool_outcome_unknown"))


def _event(call: ExecutionCall, action: AuditAction, error_code: str | None = None) -> AuditEvent:
    return audit_row(
        NewAuditEvent(
            workspace_id=call.owner.workspace_id,
            actor=AuditActor.MODEL,
            action=action,
            app_id=call.owner.app_id,
            run_id=call.run_id,
            tool=call.tool,
            arguments=call.arguments,
            arguments_hash=call.arguments_hash,
            error_code=error_code,
            details={"call_id": call.call_id, "end_user_id": str(call.owner.end_user_id)},
        )
    )


def _execution(row: ToolExecution) -> Execution:
    sources = tuple(source_record(item) for item in row.sources)
    return Execution(row.tool, row.arguments_hash, row.status, ToolOutcome(row.result, row.error_code, sources))
