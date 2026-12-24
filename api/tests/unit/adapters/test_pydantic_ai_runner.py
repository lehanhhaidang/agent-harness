"""The Pydantic AI runner streams text, runs tools, stops on request, and translates failures. No network."""

import json
import time
from collections.abc import AsyncIterator
from dataclasses import replace
from threading import Event
from typing import Any
from uuid import uuid4

import pytest
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.messages import ModelRequest as AgentRequest
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from adapters.agent_runtime.pydantic_ai_runner import PydanticAIChatRunner, ToolLimits
from domain.tools.calls import arguments_hash
from enums.approvals import InputAction, InputKind
from enums.chat import ToolCallStatus
from enums.providers import ProviderErrorKind
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.chat.contracts import (
    AgentResume,
    ChatModelError,
    DecidedCall,
    InputAnswer,
    InputAsk,
    InputOption,
    MessageSource,
    ModelRequest,
    ModelResult,
    RunnerEvent,
    RunTool,
    TextChunk,
    ToolCall,
    ToolCallBegan,
    ToolCallEnded,
    ToolLimitReachedError,
    ToolOutcome,
    Turn,
    WorkflowWait,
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


def test_a_call_that_needs_approval_is_refused_where_the_run_cannot_wait() -> None:
    made: list[ToolCall] = []

    def lookup(call: ToolCall) -> ToolOutcome:
        made.append(call)
        return ToolOutcome.ok("done")

    asks = replace(tool(lookup), needs_approval=lambda arguments: arguments["order_id"] == "A1")
    result, _ = run(PydanticAIChatRunner(lambda *_: tool_then_answer(), OUTBOUND), replace(REQUEST, tools=(asks,)))

    assert made == []
    assert [c.error_code for c in result.tool_calls] == ["approval_not_supported_in_app_tool"]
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


class Approved:
    """A tool that always asks, and the steps of a run that uses it."""

    def __init__(self, calls: int = 1, limits: ToolLimits | None = None) -> None:
        self.made: list[ToolCall] = []
        self.runner = PydanticAIChatRunner(lambda *_: tool_then_answer(calls=calls), OUTBOUND, limits)
        asks = replace(tool(self._invoke), needs_approval=lambda _: True)
        self.request = replace(REQUEST, tools=(asks,), can_pause=True)

    def _invoke(self, call: ToolCall) -> ToolOutcome:
        self.made.append(call)
        return ToolOutcome.ok("shipped")

    def resumed(self, paused: ModelResult, **changes: Any) -> ModelRequest:
        """`paused` continued with every call approved, its state read back from JSON as from the database."""
        decisions = tuple(
            replace(DecidedCall(c.call_id, c.tool, c.arguments, arguments_hash(c.arguments)), **changes)
            for c in paused.pending
        )
        state = json.loads(json.dumps(paused.state))
        return replace(self.request, question="", resume=AgentResume(state, decisions))


def test_a_call_that_needs_approval_pauses_and_runs_once_approved() -> None:
    world = Approved()

    paused, events = run(world.runner, world.request)
    assert (paused.completed, paused.tool_calls, world.made) == (False, (), [])
    assert [(c.tool, c.arguments) for c in paused.pending] == [("lookup_order", {"order_id": "A1"})]
    assert not [e for e in events if isinstance(e, ToolCallBegan)]
    done, events = run(world.runner, world.resumed(paused))

    assert (done.completed, done.pending) == (True, ())
    assert [c.arguments for c in world.made] == [{"order_id": "A1"}]
    assert [c.result for c in done.tool_calls] == ["shipped"]
    assert done.usage.input_tokens > paused.usage.input_tokens
    assert [type(e) for e in events][:2] == [ToolCallBegan, ToolCallEnded]


def test_a_refused_call_is_reported_as_failed_and_not_made() -> None:
    world = Approved()
    paused, _ = run(world.runner, world.request)
    refusal = ToolOutcome.error("approval_rejected", "Not approved.")

    done, events = run(world.runner, world.resumed(paused, refusal=refusal))

    assert (done.completed, world.made) == (True, [])
    assert [(c.status, c.error_code) for c in done.tool_calls] == [(ToolCallStatus.FAILED, "approval_rejected")]
    assert [e.error_code for e in events if isinstance(e, ToolCallEnded)] == ["approval_rejected"]


def test_a_call_with_other_arguments_than_the_approved_ones_is_not_made() -> None:
    world = Approved()
    paused, _ = run(world.runner, world.request)

    done, _ = run(world.runner, world.resumed(paused, arguments_hash=arguments_hash({"order_id": "B2"})))

    assert world.made == []
    assert [c.error_code for c in done.tool_calls] == ["tool_not_allowed"]


def test_an_approval_covers_one_call_only() -> None:
    world = Approved(calls=2)
    paused, _ = run(world.runner, world.request)

    again, _ = run(world.runner, world.resumed(paused))

    assert len(world.made) == 1
    assert len(again.pending) == 1


def test_the_limit_of_tool_calls_covers_the_parts_of_a_run_together() -> None:
    world = Approved(calls=9, limits=ToolLimits(max_tool_calls=2))
    result, _ = run(world.runner, world.request)
    result, _ = run(world.runner, world.resumed(result))

    with pytest.raises(ToolLimitReachedError):
        run(world.runner, world.resumed(result))
    assert len(world.made) == 2


def test_calls_past_the_limit_of_waiting_ones_are_refused() -> None:
    world = Approved(limits=ToolLimits(max_pending_approvals=0))

    result, _ = run(world.runner, world.request)

    assert (result.pending, [c.error_code for c in result.tool_calls]) == ((), ["too_many_approvals"])


class Asking:
    """A tool that asks the person chatting to choose first, and the steps of a run that uses it (spec P4-01)."""

    QUESTION = InputAsk(
        InputKind.CHOOSE, "Which warehouse?", options=(InputOption("n", "North"), InputOption("s", "South"))
    )

    def __init__(self, *, approval: bool = False) -> None:
        self.made: list[ToolCall] = []
        self.runner = PydanticAIChatRunner(lambda *_: tool_then_answer(), OUTBOUND)
        asking = replace(tool(self._invoke), asks=lambda call: None if call.answer else self.QUESTION)
        if approval:
            asking = replace(asking, needs_approval=lambda _: True)
        self.request = replace(REQUEST, tools=(asking,), can_pause=True)

    def _invoke(self, call: ToolCall) -> ToolOutcome:
        self.made.append(call)
        return ToolOutcome.ok(f"answered {call.answer.for_model() if call.answer else None}")

    def resumed(self, paused: ModelResult, answer: InputAnswer | None) -> ModelRequest:
        decisions = tuple(
            DecidedCall(c.call_id, c.tool, c.arguments, arguments_hash(c.arguments), answer=answer)
            for c in paused.pending
        )
        state = json.loads(json.dumps(paused.state))
        return replace(self.request, question="", resume=AgentResume(state, decisions))


def test_a_call_that_asks_pauses_with_its_question_and_runs_with_the_answer() -> None:
    world = Asking()

    paused, events = run(world.runner, world.request)
    assert (paused.completed, world.made) == (False, [])
    assert [c.ask for c in paused.pending] == [Asking.QUESTION]
    assert not [e for e in events if isinstance(e, ToolCallBegan)]
    answer = InputAnswer(InputAction.ACCEPT, {"choice": ["s"]})
    done, _ = run(world.runner, world.resumed(paused, answer))

    assert done.completed
    assert [(c.arguments, c.answer) for c in world.made] == [({"order_id": "A1"}, answer)]
    assert "choice" not in json.dumps(done.tool_calls[0].arguments)


def test_a_declined_question_still_reaches_the_tool() -> None:
    world = Asking()
    paused, _ = run(world.runner, world.request)

    run(world.runner, world.resumed(paused, InputAnswer(InputAction.DECLINE)))

    assert [c.answer for c in world.made] == [InputAnswer(InputAction.DECLINE)]


def test_a_question_is_refused_where_the_run_cannot_wait() -> None:
    world = Asking()

    result, _ = run(world.runner, replace(world.request, can_pause=False))

    assert (result.pending, world.made) == ((), [])
    assert [c.error_code for c in result.tool_calls] == ["approval_not_supported_in_app_tool"]


def test_a_call_needing_approval_asks_its_question_after_it_was_approved() -> None:
    world = Asking(approval=True)
    approval, _ = run(world.runner, world.request)
    assert [c.ask for c in approval.pending] == [None]

    question, _ = run(world.runner, world.resumed(approval, None))
    assert [c.ask for c in question.pending] == [Asking.QUESTION]
    done, _ = run(world.runner, world.resumed(question, InputAnswer(InputAction.ACCEPT, {"choice": ["n"]})))

    assert done.completed
    assert len(world.made) == 1


@pytest.mark.parametrize("fail", [False, True])
def test_final_request_synthesizes_without_tools_and_preserves_calls_on_failure(fail: bool) -> None:
    async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        if not any(isinstance(part, ToolReturnPart) for m in messages for part in m.parts):
            assert info.function_tools
            yield {0: DeltaToolCall(name="lookup_order", json_args='{"order_id":"A1"}', tool_call_id="one")}
            return
        assert not info.function_tools
        assert "Answer immediately" in (info.instructions or "")
        if fail:
            raise ModelHTTPError(status_code=429, model_name="m")
        yield "done"

    runner = PydanticAIChatRunner(lambda *_: FunctionModel(stream_function=stream), OUTBOUND)
    request = replace(_with_tools(lambda _: ToolOutcome.ok("found")), max_tool_calls=1)
    if fail:
        with pytest.raises(ChatModelError) as caught:
            run(runner, request)
        assert caught.value.tool_calls[0].result == "found"
    else:
        result, _ = run(runner, request)
        assert result.completed
        assert len(result.tool_calls) == 1


def test_stop_while_tool_is_blocked() -> None:
    started, release = Event(), Event()

    def blocked(_call: ToolCall) -> ToolOutcome:
        started.set()
        return ToolOutcome.ok(str(release.wait(4)))

    runner = PydanticAIChatRunner(lambda *_: tool_then_answer(), OUTBOUND)
    try:
        before = time.monotonic()
        result, events = run(runner, replace(_with_tools(blocked), should_stop=started.is_set))
        assert time.monotonic() - before < 3
        assert not result.completed
        assert isinstance(events[-2], ToolCallBegan)
        assert isinstance(events[-1], ToolCallEnded)
        assert events[-1].status == ToolCallStatus.FAILED
    finally:
        release.set()


def test_timeout_is_not_a_user_stop() -> None:
    runner = PydanticAIChatRunner(lambda *_: tool_then_answer(), OUTBOUND)

    def slow(_call: ToolCall) -> ToolOutcome:
        time.sleep(0.5)
        return ToolOutcome.ok("late")

    with pytest.raises(ChatModelError) as caught:
        run(runner, replace(_with_tools(slow), timeout_seconds=0.1))
    assert caught.value.kind == ProviderErrorKind.UNAVAILABLE


def test_a_run_near_the_context_window_keeps_only_its_newest_tool_results() -> None:
    """Spec P4-15: what the run stores about its calls stays whole. The scripted model reports almost no input tokens,
    so one result alone passes 70% of this small window."""
    seen: list[list[str]] = []

    async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        del info
        returns = [str(p.content) for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        seen.append(returns)
        if len(returns) < 5:
            yield {0: DeltaToolCall("lookup_order", json_args='{"order_id": "A1"}', tool_call_id=f"c{len(returns)}")}
        else:
            yield "Done."

    runner = PydanticAIChatRunner(lambda *_: FunctionModel(stream_function=stream), OUTBOUND)
    request = replace(REQUEST, tools=(tool(lambda _: ToolOutcome.ok("word " * 400)),), context_window=600)

    result, _ = run(runner, request)

    assert [("word word" in text) for text in seen[-1]] == [False, False, True, True, True]
    assert all("word word" in call.result for call in result.tool_calls)


class Waits:
    """A tool that starts a workflow and waits for its result (spec W10-03)."""

    WAIT = WorkflowWait(uuid4(), 300)

    def __init__(self, calls: int = 1, limits: ToolLimits | None = None) -> None:
        self.made: list[ToolCall] = []
        self.runner = PydanticAIChatRunner(lambda *_: tool_then_answer(calls=calls), OUTBOUND, limits)
        waits = replace(tool(self._invoke), waits=True, repeatable=True)
        self.request = replace(REQUEST, tools=(waits,), can_pause=True)

    def _invoke(self, call: ToolCall) -> ToolOutcome:
        self.made.append(call)
        return ToolOutcome.ok("refunded") if call.answer else ToolOutcome(wait=self.WAIT)


def test_a_call_that_waits_pauses_and_is_announced_once_and_counted_once() -> None:
    world = Waits(limits=ToolLimits(max_tool_calls=1))

    paused, events = run(world.runner, world.request)
    assert (paused.completed, [c.wait for c in paused.pending]) == (False, [Waits.WAIT])
    assert [e.again for e in events if isinstance(e, ToolCallBegan)] == [False]
    decisions = tuple(
        DecidedCall(
            c.call_id,
            c.tool,
            c.arguments,
            arguments_hash(c.arguments),
            answer=InputAnswer(InputAction.ACCEPT),
            started=True,
        )
        for c in paused.pending
    )
    state = json.loads(json.dumps(paused.state))
    done, events = run(world.runner, replace(world.request, question="", resume=AgentResume(state, decisions)))

    assert done.completed
    assert [c.result for c in done.tool_calls] == ["refunded"]
    assert [e.again for e in events if isinstance(e, ToolCallBegan)] == [True]


def test_a_waiting_call_is_not_made_where_the_run_cannot_pause() -> None:
    world = Waits()

    result, _ = run(world.runner, replace(world.request, can_pause=False))

    assert (result.pending, world.made) == ((), [])
    assert [c.error_code for c in result.tool_calls] == ["workflow_wait_not_supported"]


def test_waiting_calls_past_the_limit_are_not_made() -> None:
    world = Waits(limits=ToolLimits(max_pending_approvals=0))

    result, _ = run(world.runner, world.request)

    assert (result.pending, world.made) == ((), [])
    assert [c.error_code for c in result.tool_calls] == ["too_many_approvals"]
