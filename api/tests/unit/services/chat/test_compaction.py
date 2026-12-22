"""Summaries of long conversations (spec P4-15)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from enums.providers import ProviderErrorKind
from libs.caller import WorkspaceId
from services.chat.compaction import ConversationMemory
from services.chat.contracts import (
    ChatConfig,
    ChatModelError,
    ConversationId,
    RunId,
    RunRecord,
    StoredSummary,
    Turn,
    WrittenSummary,
)
from tests.fakes.chat import FixedConfig, FixedCredentials
from tests.unit.services.chat.test_chat_services import CONFIG, Harness, user

BUDGETED = replace(CONFIG, memory_tokens=100)
"""Each turn of `chat` costs 20 (counted in characters), so the fifth passes 80."""


class InMemorySummaries:
    def __init__(self) -> None:
        self.rows: dict[ConversationId, StoredSummary] = {}

    def get(self, run: RunRecord) -> StoredSummary | None:
        return self.rows.get(run.conversation_id)

    def save(self, run: RunRecord, summary: StoredSummary, replaces: RunId | None) -> bool:
        current = self.rows.get(run.conversation_id)
        if (current.covered_until if current else None) != replaces:
            return False
        self.rows[run.conversation_id] = summary
        return True


@dataclass
class ScriptedSummarizer:
    text: str = "They talked."
    fail: bool = False
    asked: list[tuple[str, list[str]]] = field(default_factory=list)

    def summarize(
        self,
        config: ChatConfig,
        credentials: Mapping[str, str],
        turns: Sequence[Turn],
        *,
        previous: str,
        max_tokens: int,
    ) -> WrittenSummary:
        del config, credentials, max_tokens
        self.asked.append((previous, [turn.query for turn in turns]))
        if self.fail:
            raise ChatModelError(ProviderErrorKind.UNAVAILABLE)
        return WrittenSummary(self.text, input_tokens=10, output_tokens=2)


class Window:
    def window(self, workspace_id: WorkspaceId, provider: str, model: str) -> int:
        del workspace_id, provider, model
        return 1000


class Compactions:
    def __init__(self) -> None:
        self.queued: list[RunId] = []

    def enqueue_compaction(self, run_id: RunId) -> None:
        self.queued.append(run_id)


class World:
    def __init__(self, config: ChatConfig = BUDGETED) -> None:
        self.harness = Harness(config=config)
        self.summaries, self.summarizer, self.queue = InMemorySummaries(), ScriptedSummarizer(), Compactions()
        self.memory = ConversationMemory(
            runs=self.harness.store,
            summaries=self.summaries,
            configs=FixedConfig(config),
            credentials=FixedCredentials(),
            windows=Window(),
            summarizer=self.summarizer,
            queue=self.queue,
            count_tokens=len,
        )
        self.worker = replace(self.harness.worker, memory=self.memory, windows=Window(), count_tokens=len)
        self.caller = user()
        self.conversation: ConversationId | None = None

    def chat(self, count: int, start: int = 0) -> None:
        for number in range(start, start + count):
            started = self.harness.chat.start(self.caller, self.conversation, f"q{number:08}")
            self.conversation = started.conversation_id
            self.worker.execute(started.run_id)

    @property
    def request(self):
        return self.harness.runner.requests[-1]


def test_a_filled_conversation_is_summarized_after_the_answer_and_goes_on_from_the_summary() -> None:
    world = World()

    world.chat(4)
    assert world.queue.queued == []
    world.chat(1, start=4)
    [run_id] = world.queue.queued
    assert world.summarizer.asked == []

    world.memory.compact(run_id)
    assert world.summarizer.asked == [("", ["q00000000", "q00000001", "q00000002"])]

    world.chat(1, start=5)
    assert world.request.history_summary == "They talked."
    assert [turn.query for turn in world.request.history] == ["q00000003", "q00000004"]


def test_the_next_summary_updates_the_one_before_and_adds_up_tokens() -> None:
    world = World()
    world.chat(5)
    world.memory.compact(world.queue.queued.pop())
    world.chat(2, start=5)

    world.memory.compact(world.queue.queued.pop())

    assert world.summarizer.asked[1] == ("They talked.", ["q00000003", "q00000004"])
    [summary] = world.summaries.rows.values()
    assert (summary.input_tokens, summary.output_tokens) == (20, 4)


def test_a_failed_or_empty_summary_changes_nothing_and_the_next_answer_asks_again() -> None:
    world = World()
    world.chat(5)
    world.summarizer.fail = True
    world.memory.compact(world.queue.queued[-1])
    world.summarizer.fail, world.summarizer.text = False, "  "
    world.memory.compact(world.queue.queued[-1])

    assert world.summaries.rows == {}
    world.chat(1, start=5)
    assert len(world.queue.queued) == 2
    assert world.request.history_summary == ""
    assert world.request.history[-1].query == "q00000004"


def test_a_second_worker_does_not_summarize_again() -> None:
    world = World()
    world.chat(5)

    world.memory.compact(world.queue.queued[0])
    world.memory.compact(world.queue.queued[0])

    assert len(world.summarizer.asked) == 1


def test_switched_off_old_turns_are_only_left_out() -> None:
    world = World(replace(BUDGETED, summarize_history=False))
    world.chat(8)

    assert world.queue.queued == []
    assert world.request.history_summary == ""
    assert len(world.request.history) == 5


def test_a_broken_check_does_not_fail_the_answer() -> None:
    world = World()

    def broken(_: RunId) -> None:
        raise ConnectionError

    world.queue.enqueue_compaction = broken  # pyrefly: ignore[bad-assignment]
    world.chat(5)

    assert all(run.status == "succeeded" for run in world.harness.store.runs.values())
