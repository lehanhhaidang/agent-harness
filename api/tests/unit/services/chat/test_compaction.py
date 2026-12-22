"""Summaries of long conversations (spec P4-15)."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from enums.providers import ProviderErrorKind
from libs.caller import WorkspaceId
from services.chat.compaction import ConversationMemory
from services.chat.contracts import (
    ChatConfig,
    ChatModelError,
    ConversationId,
    ModelRequest,
    ModelResult,
    RunId,
    RunnerEvent,
    RunRecord,
    StoredSummary,
    TextChunk,
    Turn,
    WrittenSummary,
)
from tests.fakes.chat import FixedConfig, FixedCredentials, ScriptedRunner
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


class RefusingRunner(ScriptedRunner):
    """Refuses a prompt whose history has more than `most` turns, after `events`."""

    def __init__(self, most: int, events: Sequence[RunnerEvent] = ()) -> None:
        super().__init__()
        self.most, self.events = most, events

    def run(self, request: ModelRequest, sink: Callable[[RunnerEvent], bool]) -> ModelResult:
        if len(request.history) > self.most:
            self.requests.append(request)
            for event in self.events:
                sink(event)
            raise ChatModelError(ProviderErrorKind.CONTEXT_TOO_LONG)
        return super().run(request, sink)


def last_run(world: World) -> RunRecord:
    return list(world.harness.store.runs.values())[-1]


def refused(runner: RefusingRunner) -> World:
    """A conversation of three turns, then a question the runner may refuse."""
    world = World()
    world.chat(3)
    world.worker = replace(world.worker, model=runner)
    world.chat(1, start=3)
    return world


def test_a_prompt_refused_as_too_long_is_sent_once_more_with_less_history() -> None:
    runner = RefusingRunner(most=1)
    world = refused(runner)

    assert [len(request.history) for request in runner.requests] == [3, 1]
    assert last_run(world).status == "succeeded"


def test_a_second_refusal_tells_the_user_to_start_again() -> None:
    runner = RefusingRunner(most=0)
    world = refused(runner)

    assert len(runner.requests) == 2
    assert (last_run(world).status, last_run(world).error_code) == ("failed", "context_too_long")


def test_a_refusal_after_the_answer_began_is_not_tried_again() -> None:
    runner = RefusingRunner(most=1, events=[TextChunk("Let me see")])
    world = refused(runner)

    assert len(runner.requests) == 1
    assert (last_run(world).answer, last_run(world).error_code) == ("Let me see", "context_too_long")
