"""At most one invocation per call, whatever is delivered again (spec P3-07, item 10)."""

from dataclasses import replace
from uuid import uuid4

import pytest

from domain.tools.calls import arguments_hash, idempotency_key
from enums.approvals import ToolExecutionStatus
from enums.chat import MessageStatus
from libs.caller import AppId, DeploymentId, EndUserId, WorkspaceId
from services.chat.contracts import ConversationId, Owner, RunId, RunRecord, RunTool, ToolCall, ToolOutcome
from services.tool_calls.ledger import ToolLedger
from tests.fakes.audit import MemoryExecutions

OWNER = Owner(WorkspaceId(uuid4()), AppId(uuid4()), DeploymentId(uuid4()), EndUserId(uuid4()))
RUN = RunRecord(RunId(uuid4()), ConversationId(uuid4()), OWNER, "Q", {}, MessageStatus.RUNNING, "", None)


class Mailer:
    def __init__(self) -> None:
        self.calls: list[ToolCall] = []
        self.ledger = ToolLedger(MemoryExecutions())
        self.tool = RunTool("send", "Send.", {"type": "object"}, self._send)
        self.error: Exception | None = None

    @property
    def store(self) -> MemoryExecutions:
        store = self.ledger.store
        assert isinstance(store, MemoryExecutions)
        return store

    def _send(self, call: ToolCall) -> ToolOutcome:
        self.calls.append(call)
        if self.error is not None:
            raise self.error
        return ToolOutcome.ok(f"sent {len(self.calls)}")

    def send(self, call_id: str = "c1", refusal: ToolOutcome | None = None, **arguments: str) -> ToolOutcome:
        return self.ledger.invoke(self.tool, ToolCall(call_id, arguments), RUN, lambda: refusal)


@pytest.fixture
def mailer() -> Mailer:
    return Mailer()


def test_a_repeated_call_gets_the_stored_result(mailer) -> None:
    first, again = mailer.send(to="a"), mailer.send(to="a")

    assert (first.text, again.text, len(mailer.calls)) == ("sent 1", "sent 1", 1)
    assert mailer.calls[0].idempotency_key == f"{RUN.run_id}:c1"
    assert mailer.store.log == ["allowed", "succeeded"]


def test_a_call_whose_worker_died_is_not_repeated(mailer) -> None:
    mailer.send(to="a")
    key, row = next(iter(mailer.store.rows.items()))
    mailer.store.rows[key] = type(row)(row.tool, row.arguments_hash, ToolExecutionStatus.STARTED, ToolOutcome())

    again = mailer.send(to="a")

    assert (again.error_code, len(mailer.calls)) == ("tool_outcome_unknown", 1)


def test_a_repeatable_call_whose_worker_died_is_made_again_under_the_same_key(mailer) -> None:
    mailer.tool = replace(mailer.tool, repeatable=True)
    mailer.send(to="a")
    key, row = next(iter(mailer.store.rows.items()))
    mailer.store.rows[key] = type(row)(row.tool, row.arguments_hash, ToolExecutionStatus.STARTED, ToolOutcome())

    assert mailer.send(to="a").text == "sent 2"
    assert [c.idempotency_key for c in mailer.calls] == [key, key]
    assert mailer.send(to="a").text == "sent 2"


def test_a_provider_that_reuses_call_ids_still_gets_each_call_made(mailer) -> None:
    results = [mailer.send(to=to).text for to in ("a", "b", "b", "a")]

    assert results == ["sent 1", "sent 2", "sent 2", "sent 1"]


def test_a_refused_call_is_not_recorded_as_made_and_may_be_made_later(mailer) -> None:
    refused = mailer.send(refusal=ToolOutcome.error("tool_rate_limited"), to="a")

    assert (refused.error_code, mailer.calls) == ("tool_rate_limited", [])
    assert mailer.send(to="a").text == "sent 1"
    assert mailer.send(refusal=ToolOutcome.error("tool_rate_limited"), to="a").text == "sent 1"


def test_a_tool_that_raises_is_recorded_as_failed(mailer) -> None:
    mailer.error = ValueError("boom")
    with pytest.raises(ValueError, match="boom"):
        mailer.send(to="a")

    assert mailer.send(to="a").error_code == "tool_error"
    assert len(mailer.calls) == 1


def test_keys_fit_a_header_and_hashes_ignore_key_order() -> None:
    long, strange = idempotency_key(RUN.run_id, "x" * 500), idempotency_key(RUN.run_id, "gọi\n1")

    for key in (long, strange):
        assert key.startswith(f"{RUN.run_id}:")
        assert key.isascii()
        assert key.isprintable()
        assert len(key) <= 200
    assert arguments_hash({"a": 1, "b": {"c": 2}}) == arguments_hash({"b": {"c": 2}, "a": 1})
    assert arguments_hash({"a": 1}) != arguments_hash({"a": "1"})
