"""The history after a summary, and the summary itself, in PostgreSQL (spec P4-15)."""

from uuid import UUID

from fastapi.testclient import TestClient

from enums.chat import MessageStatus
from repositories.chat.chat_repository import SqlChatStore
from services.chat.contracts import NewRun, RunId, RunOutcome, RunRecord, StoredSummary
from services.chat.events import Usage
from tests.integration.controllers.test_input_requests import World


def answered(store: SqlChatStore, like: RunRecord, query: str, *, finish: bool = True) -> RunId:
    run_id = store.create_run(like.owner, like.conversation_id, NewRun(query=query, variables={}))
    if finish:
        assert store.claim(run_id)
        store.finish(run_id, MessageStatus.SUCCEEDED, "answer", RunOutcome(usage=Usage(), latency_ms=1))
    return run_id


def test_history_goes_on_after_a_summary_which_is_saved_once_and_deleted_with_its_conversation(
    client: TestClient,
) -> None:
    world = World(client)
    store, summaries = world.services.chat_memory.runs, world.services.chat_memory.summaries
    assert isinstance(store, SqlChatStore)
    first = store.load(RunId(UUID(world.ask()["run_id"])))
    assert first is not None
    a, b, c = (answered(store, first, query) for query in "abc")

    def queries(**options: object) -> list[str]:
        return [turn.query for turn in store.history(first, 10, **options)]  # pyrefly: ignore[bad-argument-type]

    assert queries() == ["a", "b", "c"]
    assert queries(after=a) == ["b", "c"]
    assert [turn.query for turn in store.history(first, 1, after=a)] == ["c"]
    assert queries(after=c) == []
    # The first run still waits for an answer and may succeed later: nothing after it may be summarized yet.
    assert queries(settled=True) == []

    assert summaries.get(first) is None
    assert summaries.save(first, StoredSummary("one", a, 10, 2), replaces=None)
    assert not summaries.save(first, StoredSummary("late", b), replaces=None)
    assert not summaries.save(first, StoredSummary("late", c), replaces=b)
    assert summaries.save(first, StoredSummary("two", b, 20, 4), replaces=a)
    assert summaries.get(first) == StoredSummary("two", b, 20, 4)

    store.delete_conversation(first.owner, first.conversation_id)
    assert summaries.get(first) is None
    assert not summaries.save(first, StoredSummary("late", b), replaces=None)
