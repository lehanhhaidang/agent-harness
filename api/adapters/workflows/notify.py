"""Tell workflows when a chat run they wait on has ended (spec P4-05, item 12).

Wraps the chat's `RunStore`: after a run ends, the workflow run whose Agent node waits on it is queued again. A run
of no workflow is looked up and left alone.
"""

from collections.abc import Callable
from uuid import UUID

from enums.chat import MessageStatus
from services.chat.contracts import RunId, RunOutcome, RunRecord, RunStore, Turn


class WorkflowNotifyingRunStore:
    def __init__(self, inner: RunStore, ended: Callable[[UUID], None]) -> None:
        self._inner = inner
        self._ended = ended

    def load(self, run_id: RunId) -> RunRecord | None:
        return self._inner.load(run_id)

    def claim(self, run_id: RunId) -> bool:
        return self._inner.claim(run_id)

    def history(self, run: RunRecord, limit: int, *, after: RunId | None = None, settled: bool = False) -> list[Turn]:
        return self._inner.history(run, limit, after=after, settled=settled)

    def finish(self, run_id: RunId, status: MessageStatus, answer: str, result: RunOutcome) -> None:
        self._inner.finish(run_id, status, answer, result)
        self._ended(run_id)


class LateRunEnd:
    """Calls the workflow side once it exists: the chat is built before workflows, which reuse it."""

    def __init__(self) -> None:
        self.target: Callable[[UUID], None] | None = None

    def __call__(self, run_id: UUID) -> None:
        if self.target is not None:
            self.target(run_id)
