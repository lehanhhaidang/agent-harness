"""Multi-turn query rewriting and agent-driven retrieval skip behavior (spec P1-later-04)."""

from collections.abc import Callable
from dataclasses import dataclass, field

from enums.providers import ProviderErrorKind
from services.chat.contracts import ChatConfig, ChatModelError, ModelRequest, ModelResult, RunnerEvent, TextChunk, Turn
from services.chat.events import Usage
from services.chat.query_rewriter import (
    REWRITE_MAX_OUTPUT_CHARS,
    REWRITE_MAX_TOKENS,
    REWRITE_TEMPERATURE,
    REWRITE_TIMEOUT_SECONDS,
    rewrite_query,
)


@dataclass
class _FakeRunner:
    answer: str = ""
    fail: bool = False
    requests: list[ModelRequest] = field(default_factory=list)

    def run(self, request: ModelRequest, sink: Callable[[RunnerEvent], bool]) -> ModelResult:
        self.requests.append(request)
        if self.fail:
            raise ChatModelError(ProviderErrorKind.UNAVAILABLE)
        if self.answer:
            sink(TextChunk(self.answer))
        return ModelResult(usage=Usage(), completed=True)


CONFIG = ChatConfig(provider="openai", model="gpt-4o-mini", prompt_template="Help.", prompt_version=1)


def test_rewrite_skips_turn_one_with_empty_history() -> None:
    runner = _FakeRunner(answer="should not be called")

    rewritten = rewrite_query(runner, CONFIG, {"api_key": "k"}, (), "Lôi đội trưởng là ai?")

    assert rewritten == "Lôi đội trưởng là ai?"
    assert runner.requests == []


def test_rewrite_resolves_follow_up_and_caps_length() -> None:
    runner = _FakeRunner(answer='"Lôi đội trưởng còn sống hay đã chết trong Quang Âm Chi Ngoại"')
    history = (Turn(query="Lôi đội trưởng là ai?", answer="Lôi Đội là đội trưởng trong Quang Âm Chi Ngoại."),)

    rewritten = rewrite_query(runner, CONFIG, {"api_key": "k"}, history, "ông ấy còn sống không?")

    assert rewritten == "Lôi đội trưởng còn sống hay đã chết trong Quang Âm Chi Ngoại"
    assert len(runner.requests) == 1
    assert "Lôi Đội" in runner.requests[0].question
    assert runner.requests[0].temperature == REWRITE_TEMPERATURE
    assert runner.requests[0].max_tokens == REWRITE_MAX_TOKENS
    assert runner.requests[0].timeout_seconds == REWRITE_TIMEOUT_SECONDS

    long_runner = _FakeRunner(answer="x" * 500)
    assert len(rewrite_query(long_runner, CONFIG, {"api_key": "k"}, history, "tiếp")) == REWRITE_MAX_OUTPUT_CHARS


def test_rewrite_falls_back_silently_on_error_or_blank_output() -> None:
    history = (Turn(query="q1", answer="a1"),)

    assert rewrite_query(_FakeRunner(fail=True), CONFIG, {"api_key": "k"}, history, "ông ấy?") == "ông ấy?"
    assert rewrite_query(_FakeRunner(answer="   "), CONFIG, {"api_key": "k"}, history, "ông ấy?") == "ông ấy?"
