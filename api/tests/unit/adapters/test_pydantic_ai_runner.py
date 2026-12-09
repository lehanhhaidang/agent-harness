"""The Pydantic AI runner streams text, runs tools, stops on request, and translates failures. No network."""

import time
from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Any
from uuid import uuid4

import pytest
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.messages import ModelRequest as AgentRequest
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from adapters.agent_runtime.pydantic_ai_runner import PydanticAIChatRunner, ToolLimits
from enums.chat import ToolCallStatus
from enums.providers import ProviderErrorKind
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.chat.contracts import (
    ChatModelError,
    MessageSource,
    ModelRequest,
    RunnerEvent,
    RunTool,
    TextChunk,
    ToolCall,
    ToolCallBegan,
    ToolCallEnded,
    ToolLimitReachedError,
    ToolOutcome,
    Turn,
)
from tests.fakes.chat import scripted_model

OUTBOUND = GuardedOutboundHttp(OutboundPolicy())
REQUEST = ModelRequest(
    provider="p", model="m", credentials={}, system_prompt="Be brief.", history=[Turn("Hi", "Hello")], question="Q?"
)
ORDER_SCHEMA = {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}


def tool(invoke: Any, name: str = "lookup_order") -> RunTool:
    return RunTool(name=name, description="Look up an order.", parameters=ORDER_SCHEMA, invoke=invoke)


def tool_then_answer(calls: int = 1) -> FunctionModel:
    """Calls `lookup_order` `calls` times (one per model request), then answers with the last tool result."""

    async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        returns = [p for m in messages if isinstance(m, AgentRequest) for p in m.parts if isinstance(p, ToolReturnPart)]
        if len(returns) < calls:
            yield "Checking. "
            yield {
                0: DeltaToolCall(name="lookup_order", json_args='{"order_id": "A1"}', tool_call_id=f"c{len(returns)}")
            }
            return
        yield "Result: " + str(returns[-1].content)[-40:]

    return FunctionModel(stream_function=stream)


def run(runner: PydanticAIChatRunner, request: ModelRequest = REQUEST, stop_after: int | None = None):
    events: list[RunnerEvent] = []

    def sink(event: RunnerEvent) -> bool:
        events.append(event)
        return stop_after is None or len(events) < stop_after

    return runner.run(request, sink), events


def test_streams_all_chunks_and_reports_usage() -> None:
    result, events = run(PydanticAIChatRunner(scripted_model(["One", " two", " three"]), OUTBOUND))

    assert "".join(e.text for e in events if isinstance(e, TextChunk)) == "One two three"
    assert result.completed
    assert result.usage.output_tokens > 0
    assert result.tool_calls == ()


def test_stops_when_the_sink_asks() -> None:
    result, events = run(PydanticAIChatRunner(scripted_model(["One", " two", " three"]), OUTBOUND), stop_after=1)

    assert not result.completed
    assert len(events) == 1


def test_provider_errors_become_chat_model_errors() -> None:
    async def failing(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:  # pragma: no cover
        raise ModelHTTPError(status_code=429, model_name="m")
        yield ""

    runner = PydanticAIChatRunner(lambda *_: FunctionModel(stream_function=failing), OUTBOUND)

    with pytest.raises(ChatModelError) as caught:
        run(runner)
    assert caught.value.kind is ProviderErrorKind.RATE_LIMIT


def test_calls_a_tool_reports_it_in_order_and_records_it() -> None:
    seen: list[ToolCall] = []

    def lookup(call: ToolCall) -> ToolOutcome:
        seen.append(call)
        return ToolOutcome.ok("Order A1 shipped.")

    runner = PydanticAIChatRunner(lambda *_: tool_then_answer(), OUTBOUND)
    result, events = run(runner, _with_tools(lookup))

    kinds = [type(e).__name__ for e in events]
    assert kinds.index("ToolCallBegan") < kinds.index("ToolCallEnded")
    assert isinstance(events[kinds.index("ToolCallEnded")], ToolCallEnded)
    assert [c.arguments for c in seen] == [{"order_id": "A1"}]
    [call] = result.tool_calls
    assert seen[0].call_id == call.call_id
    assert (call.tool, call.status, call.arguments, call.error_code) == (
        "lookup_order",
        ToolCallStatus.SUCCEEDED,
        {"order_id": "A1"},
        None,
    )
    assert call.result == "Order A1 shipped."
    answer = "".join(e.text for e in events if isinstance(e, TextChunk))
    assert answer.startswith("Checking. ")
    assert "</tool_result>" in answer  # the model saw the spotlighted block
    assert result.completed


def _with_tools(invoke: Any, name: str = "lookup_order") -> ModelRequest:
    return ModelRequest(
        provider=REQUEST.provider,
        model=REQUEST.model,
        credentials=REQUEST.credentials,
        system_prompt=REQUEST.system_prompt,
        history=REQUEST.history,
        question=REQUEST.question,
        tools=(tool(invoke, name),),
    )


def test_a_failing_tool_is_reported_and_the_run_continues() -> None:
    def broken(_call: ToolCall) -> ToolOutcome:
        raise RuntimeError("boom")

    result, events = run(PydanticAIChatRunner(lambda *_: tool_then_answer(), OUTBOUND), _with_tools(broken))

    ended = next(e for e in events if isinstance(e, ToolCallEnded))
    assert (ended.status, ended.error_code) == (ToolCallStatus.FAILED, "tool_error")
    assert result.completed


def test_a_tool_error_outcome_is_failed_with_its_code() -> None:
    result, _ = run(
        PydanticAIChatRunner(lambda *_: tool_then_answer(), OUTBOUND),
        _with_tools(lambda _call: ToolOutcome.error("order_not_found")),
    )

    assert result.tool_calls[0].status is ToolCallStatus.FAILED
    assert result.tool_calls[0].error_code == "order_not_found"


def test_a_slow_tool_times_out() -> None:
    def slow(_call: ToolCall) -> ToolOutcome:
        time.sleep(0.5)
        return ToolOutcome.ok("late")

    runner = PydanticAIChatRunner(lambda *_: tool_then_answer(), OUTBOUND, ToolLimits(tool_timeout_seconds=0.05))
    result, _ = run(runner, _with_tools(slow))

    assert result.tool_calls[0].error_code == "tool_timeout"


def test_results_are_cut_to_the_limit() -> None:
    runner = PydanticAIChatRunner(lambda *_: tool_then_answer(), OUTBOUND, ToolLimits(result_max_chars=5))
    result, _ = run(runner, _with_tools(lambda _call: ToolOutcome.ok("abcdefghij")))

    assert result.tool_calls[0].result.startswith("abcde\n[result cut")


def test_too_many_tool_calls_raise_with_what_happened() -> None:
    runner = PydanticAIChatRunner(lambda *_: tool_then_answer(calls=5), OUTBOUND, ToolLimits(max_tool_calls=2))

    with pytest.raises(ToolLimitReachedError) as caught:
        run(runner, _with_tools(lambda _call: ToolOutcome.ok("ok")))
    assert len(caught.value.tool_calls) == 2


def test_tool_events_are_paired() -> None:
    _, events = run(
        PydanticAIChatRunner(lambda *_: tool_then_answer(calls=2), OUTBOUND),
        _with_tools(lambda _call: ToolOutcome.ok("ok")),
    )

    began = [e.call_id for e in events if isinstance(e, ToolCallBegan)]
    ended = [e.call_id for e in events if isinstance(e, ToolCallEnded)]
    assert began == ended
    assert len(began) == 2


def test_passes_the_sources_a_tool_found_to_the_sink() -> None:
    found = MessageSource(
        position=0,
        knowledge_base_id=uuid4(),
        document_id=uuid4(),
        document_name="Guide",
        segment_id=uuid4(),
        page=None,
        score=0.9,
        content="Refunds take 5 days.",
    )
    _, events = run(
        PydanticAIChatRunner(lambda *_: tool_then_answer(), OUTBOUND),
        _with_tools(lambda _call: ToolOutcome.ok("found", sources=(found,))),
    )

    [ended] = [e for e in events if isinstance(e, ToolCallEnded)]
    assert ended.sources == (found,)


def test_a_call_that_needs_approval_is_not_made() -> None:
    made: list[ToolCall] = []

    def lookup(call: ToolCall) -> ToolOutcome:
        made.append(call)
        return ToolOutcome.ok("done")

    asks = replace(tool(lookup), needs_approval=lambda arguments: arguments["order_id"] == "A1")
    result, _ = run(PydanticAIChatRunner(lambda *_: tool_then_answer(), OUTBOUND), replace(REQUEST, tools=(asks,)))

    assert made == []
    assert [c.error_code for c in result.tool_calls] == ["approval_not_available"]
    assert result.completed


def test_a_tool_that_was_not_offered_is_refused_recorded_and_not_announced() -> None:
    other = tool(lambda _call: ToolOutcome.ok("x"), name="other")
    runner = PydanticAIChatRunner(lambda *_: tool_then_answer(calls=3), OUTBOUND)

    result, events = run(runner, replace(REQUEST, tools=(other,)))

    assert result.completed
    assert {(c.tool, c.status, c.error_code) for c in result.tool_calls} == {
        ("lookup_order", ToolCallStatus.FAILED, "tool_not_allowed")
    }
    assert not [e for e in events if isinstance(e, ToolCallEnded)]


def test_the_apps_own_limit_of_tool_calls_is_kept_under_the_operators() -> None:
    def calls_made(wanted: int) -> int:
        runner = PydanticAIChatRunner(lambda *_: tool_then_answer(calls=9), OUTBOUND, ToolLimits(max_tool_calls=3))
        request = replace(_with_tools(lambda _call: ToolOutcome.ok("ok")), max_tool_calls=wanted)
        with pytest.raises(ToolLimitReachedError) as caught:
            run(runner, request)
        return len(caught.value.tool_calls)

    assert (calls_made(2), calls_made(50)) == (2, 3)
