"""The summarizer with a scripted model (spec P4-15)."""

from collections.abc import AsyncIterator

import pytest
from pydantic_ai.messages import ModelMessage, UserPromptPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from adapters.agent_runtime.summarizer import PydanticAISummarizer
from enums.chat import ToolCallStatus
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.chat.contracts import ChatConfig, ChatModelError, ToolCallRecord, Turn

CONFIG = ChatConfig(prompt_template="", prompt_version=1, provider="p", model="m")
CALL = ToolCallRecord(
    call_id="c",
    tool="list_jobs",
    arguments={},
    status=ToolCallStatus.SUCCEEDED,
    result="Job 3 pays 20",
    error_code=None,
    latency_ms=1,
)
TURNS = [Turn("My name is An", "Hi An"), Turn("List jobs", "Here are 3", (CALL,))]


def summarizer(reply: str, prompts: list[str]) -> PydanticAISummarizer:
    async def stream(messages: list[ModelMessage], _: AgentInfo) -> AsyncIterator[str]:
        prompts.extend(str(p.content) for m in messages for p in m.parts if isinstance(p, UserPromptPart))
        yield reply

    return PydanticAISummarizer(lambda *_: FunctionModel(stream_function=stream), GuardedOutboundHttp(OutboundPolicy()))


def test_every_turn_its_tool_results_and_the_earlier_summary_are_read() -> None:
    prompts: list[str] = []

    written = summarizer("An looks for a job.", prompts).summarize(
        CONFIG, {}, TURNS, previous="An lives in Hue.", max_tokens=1000
    )

    assert written.text == "An looks for a job."
    assert written.input_tokens > 0
    [prompt] = prompts
    for part in ("My name is An", "Hi An", "Job 3 pays 20", "Here are 3", "An lives in Hue.", "at most 500 words"):
        assert part in prompt


def test_one_turn_alone_can_be_summarized() -> None:
    prompts: list[str] = []

    assert summarizer("Short.", prompts).summarize(CONFIG, {}, TURNS[:1], previous="", max_tokens=1000).text == "Short."
    assert "My name is An" in prompts[0]


def test_a_model_that_writes_nothing_is_a_model_error() -> None:
    with pytest.raises(ChatModelError):
        summarizer(" ", []).summarize(CONFIG, {}, TURNS, previous="", max_tokens=1000)
