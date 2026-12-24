"""Every tool call of a run goes through here: made at most once, and written to the audit log (spec P3-07).

At-most-once, not exactly-once: the call is recorded before the tool runs. When a worker dies during the call,
nobody can know whether the action happened, so it is not repeated and the model is told so. The exception is a
`repeatable` tool, which recognizes the key and finds its earlier work.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any, Protocol

from domain.tools.calls import arguments_hash, idempotency_key
from enums.approvals import ToolExecutionStatus
from enums.tools import ToolErrorCode
from services.chat.contracts import Owner, RunId, RunRecord, RunTool, ToolCall, ToolOutcome

UNKNOWN = ToolOutcome.error(
    ToolErrorCode.TOOL_OUTCOME_UNKNOWN,
    "The connection was lost during this action, so it may or may not have happened. It was not repeated. "
    "Tell the user to check.",
)


@dataclass(frozen=True, slots=True)
class ExecutionCall:
    owner: Owner
    run_id: RunId
    key: str
    call_id: str
    tool: str
    arguments: Mapping[str, Any]
    arguments_hash: str


@dataclass(frozen=True, slots=True)
class Execution:
    """A call that was already started under the same key."""

    tool: str
    arguments_hash: str
    status: ToolExecutionStatus
    outcome: ToolOutcome


class ExecutionStore(Protocol):
    """Each write also records the matching audit event in the same transaction."""

    def find(self, key: str) -> Execution | None: ...

    def begin(self, call: ExecutionCall) -> Execution | None:
        """Insert the call as `started`. Returns the earlier one when the key is taken; nothing is written then."""
        ...

    def finish(self, call: ExecutionCall, outcome: ToolOutcome) -> None: ...

    def refuse(self, call: ExecutionCall, error_code: str) -> None:
        """Only the audit event: the call was not made and may be made later."""
        ...

    def outcome_unknown(self, call: ExecutionCall) -> None:
        """Only the audit event."""
        ...


@dataclass(frozen=True, slots=True)
class ToolLedger:
    """Invariant: a tool acts at most once per (run, call id, tool, arguments), by any number of workers."""

    store: ExecutionStore

    def invoke(
        self, tool: RunTool, call: ToolCall, run: RunRecord, admit: Callable[[], ToolOutcome | None]
    ) -> ToolOutcome:
        """`admit` may refuse a new call (a rate limit); it is not asked again about a call already made."""
        made = self._execution(tool, call, run)
        known = self.store.find(made.key)
        if known is not None and not _same(known, made):
            # Some providers number calls per response, so a later call may reuse an id.
            made = replace(made, key=idempotency_key(run.run_id, f"{call.call_id}:{made.arguments_hash}:{tool.name}"))
            known = self.store.find(made.key)
        if known is None:
            refused = admit()
            if refused is not None:
                self.store.refuse(made, refused.error_code or "")
                return refused
            known = self.store.begin(made)
        if known is not None and not (tool.repeatable and known.status is ToolExecutionStatus.STARTED):
            return self._earlier(known, made)
        try:
            outcome = tool.invoke(replace(call, idempotency_key=made.key))
        except Exception:
            self.store.finish(made, ToolOutcome.error("tool_error"))
            raise
        if outcome.wait is None:  # else it is still under way, and is made again for its result
            self.store.finish(made, outcome)
        return outcome

    def _earlier(self, known: Execution, made: ExecutionCall) -> ToolOutcome:
        if known.status is ToolExecutionStatus.STARTED:
            self.store.outcome_unknown(made)
            return UNKNOWN
        return known.outcome

    def _execution(self, tool: RunTool, call: ToolCall, run: RunRecord) -> ExecutionCall:
        return ExecutionCall(
            owner=run.owner,
            run_id=run.run_id,
            key=idempotency_key(run.run_id, call.call_id),
            call_id=call.call_id,
            tool=tool.name,
            arguments=call.arguments,
            arguments_hash=arguments_hash(call.arguments),
        )


def _same(known: Execution, made: ExecutionCall) -> bool:
    return (known.tool, known.arguments_hash) == (made.tool, made.arguments_hash)
