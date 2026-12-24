"""Run a chat turn as a Pydantic AI agent loop: stream text, call tools, answer (spec P3-01).

The runner is called from a synchronous worker, so it runs the async agent in its own event loop.
A fresh model and a fresh guarded HTTP client are built for every run and the client is closed when
the run ends, so no client is shared across event loops.

`Agent.run_stream_events` is used rather than `run_stream`: the latter stops at the first output and
does not execute tool calls made after it.

Invariants:
- Every tool call reported to the sink as begun is also reported as ended, in call order.
- A tool never raises into the agent: failures and timeouts become an error result for the model.
- Tool results reach the model spotlighted and cut to `ToolLimits.result_max_chars`.
- A call that needs approval never runs in the part of the run that asked for it: the loop stops with the call
  pending (Pydantic AI's deferred tools), and `ModelRequest.resume` continues from the returned state. Whether a
  call was approved comes from that resume only, never from a call id the model chose.
- A call that asks a question (`RunTool.asks`, spec P4-01) waits the same way, and runs again with the answer from
  the resume. The answer reaches the tool through `ToolCall.answer`, never through the arguments the model sees.
"""

import asyncio
import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from contextvars import copy_context
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic_ai import (
    Agent,
    AgentRunResultEvent,
    CancellationToken,
    DeferredToolRequests,
    DeferredToolResults,
    ModelSettings,
    RunContext,
    Tool,
)
from pydantic_ai.capabilities import PrepareTools
from pydantic_ai.exceptions import (
    AgentRunError,
    ApprovalRequired,
    ModelAPIError,
    RunCancelled,
    RunTimedOut,
    UsageLimitExceeded,
)
from pydantic_ai.messages import (
    FunctionToolCallEvent,
    ModelMessage,
    ModelMessagesTypeAdapter,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
)
from pydantic_ai.models import Model
from pydantic_ai.run import AgentRunResult
from pydantic_ai.tools import ToolApproved, ToolDefinition, ToolDenied
from pydantic_ai.usage import RunUsage, UsageLimits
from pydantic_ai_harness.compaction import ClearToolResults

from adapters.agent_runtime.history import history_messages
from domain.prompts.tool_results import cut, tool_result_block
from domain.tools.calls import arguments_hash
from enums.chat import ToolCallStatus
from enums.tools import ToolErrorCode
from libs.outbound_http import OutboundHttp, OutboundRefusedError
from providers.model.base import classify_model_error
from services.chat.contracts import (
    AgentResume,
    ChatModelError,
    DecidedCall,
    InputAnswer,
    InputAsk,
    ModelRequest,
    ModelResult,
    PendingCall,
    RunnerEvent,
    RunTool,
    TextChunk,
    ToolCall,
    ToolCallBegan,
    ToolCallEnded,
    ToolCallRecord,
    ToolCallRefused,
    ToolLimitReachedError,
    ToolOutcome,
    WorkflowWait,
)
from services.chat.events import Usage

logger = logging.getLogger(__name__)

ModelFactory = Callable[[str, str, dict[str, str], httpx.AsyncClient], Model]
"""(provider, model id, credentials, HTTP client) → Pydantic AI model."""

TOOL_ERROR = ToolErrorCode.TOOL_ERROR
TOOL_TIMEOUT = ToolErrorCode.TOOL_TIMEOUT
CLEAR_RESULTS_ABOVE = 0.7
"""Share of the context window."""
KEPT_TOOL_RESULTS = 3
STOP_POLL_INTERVAL_SECONDS = 0.25
MAX_RECORDED_NAME = 128
USAGE_FIELDS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "requests", "tool_calls")
NO_PAUSE = ToolOutcome.error(
    ToolErrorCode.APPROVAL_NOT_SUPPORTED_IN_APP_TOOL,
    "This action needs approval, which cannot be asked for here. It was not done; say so in your answer.",
)
TOO_MANY = ToolOutcome.error(
    ToolErrorCode.TOO_MANY_APPROVALS, "Too many actions already wait for approval. This one was not done."
)
CHANGED = ToolOutcome.error(ToolErrorCode.TOOL_NOT_ALLOWED, "The approved action changed. It was not done.")
NO_WAIT = ToolOutcome.error(
    ToolErrorCode.WORKFLOW_WAIT_NOT_SUPPORTED,
    "This job's result cannot be waited for here, so it was not started. Say so in your answer.",
)
NO_QUESTION = ToolOutcome.error(
    ToolErrorCode.APPROVAL_NOT_SUPPORTED_IN_APP_TOOL,
    "This needs an answer from the user, which cannot be asked for here. Answer without it.",
)


@dataclass(frozen=True, slots=True)
class ToolLimits:
    run_timeout_seconds: float = 300.0
    tool_timeout_seconds: float = 30.0
    max_tool_calls: int = 10
    result_max_chars: int = 20_000
    max_pending_approvals: int = 10


def _usage(usage: RunUsage) -> Usage:
    return Usage(
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_tokens=usage.cache_read_tokens,
        cache_write_tokens=usage.cache_write_tokens,
    )


def _refused(event: FunctionToolCallEvent, offered: set[str]) -> ToolCallRecord:
    """A call the agent loop answered itself: a tool that was not offered, or arguments it could not read.

    It is recorded for admins but not announced in the stream, which would show the chat a name the model made up.
    """
    known = event.part.tool_name in offered
    code = ToolErrorCode.INVALID_ARGUMENTS if known else ToolErrorCode.TOOL_NOT_ALLOWED
    return ToolCallRecord(
        call_id=event.part.tool_call_id,
        tool=event.part.tool_name[:MAX_RECORDED_NAME],
        arguments=event.part.args if isinstance(event.part.args, dict) else {"raw": event.part.args or ""},
        status=ToolCallStatus.FAILED,
        result="",
        error_code=code,
        latency_ms=0,
    )


def _text_of(event: object) -> str:
    if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
        return event.part.content
    if isinstance(event, PartDeltaEvent) and isinstance(event.delta, TextPartDelta):
        return event.delta.content_delta
    return ""


class _RunState:
    """What one run collects while the agent goes on: the sink's stop request and the tool calls made."""

    def __init__(self, sink: Callable[[RunnerEvent], bool], request: ModelRequest) -> None:
        self.sink = sink
        self.stop_requested = False
        self.token = CancellationToken()
        self.usage = RunUsage()
        self.executor = ThreadPoolExecutor()
        self.calls: list[ToolCallRecord] = []
        self.can_pause = request.can_pause
        self.asked = 0
        """Calls that wait for approval or an answer in this part of the run."""
        decisions = request.resume.decisions if request.resume else ()
        self.approved = {d.call_id: d for d in decisions if d.refusal is None}
        self.answers: dict[str, InputAnswer] = {d.call_id: d.answer for d in decisions if d.answer is not None}
        self.started = {d.call_id for d in decisions if d.started}
        self.questions: dict[str, InputAsk] = {}
        """What the calls that wait for an answer ask, by call id."""
        self.waits: dict[str, WorkflowWait] = {}
        """What the calls that were made and have no result yet wait for, by call id."""

    def emit(self, event: RunnerEvent) -> None:
        if not self.sink(event):
            self.stop()

    def stop(self) -> None:
        self.stop_requested = True
        self.token.cancel()

    async def poll(self, check: Callable[[], bool]) -> None:
        while not self.stop_requested:
            await asyncio.sleep(STOP_POLL_INTERVAL_SECONDS)
            if await asyncio.to_thread(check):
                self.stop()

    def refusal(
        self, spec: RunTool, ctx: RunContext[None], arguments: dict[str, Any], limits: ToolLimits
    ) -> ToolOutcome | None:
        """Why a call must not be made now, or None. Raises `ApprovalRequired` when it has to wait."""
        if ctx.tool_call_approved:
            decision = self.approved.get(ctx.tool_call_id or "")
            same = decision is not None and decision.arguments_hash == arguments_hash(arguments)
            return None if same else CHANGED
        if spec.needs_approval is None or not spec.needs_approval(arguments):
            return None
        return self._wait(NO_PAUSE, limits)

    def question(self, spec: RunTool, call: ToolCall, limits: ToolLimits) -> ToolOutcome | None:
        """Why the call must not run now, or None. Raises `ApprovalRequired` when it asks something first."""
        if spec.asks is None:
            return None
        asked = spec.asks(call)
        if asked is None or isinstance(asked, ToolOutcome):
            return asked
        self.questions[call.call_id] = asked
        return self._wait(NO_QUESTION, limits)

    def no_wait(self, spec: RunTool, limits: ToolLimits) -> ToolOutcome | None:
        """Why a call that may have to wait for its result must not be made; it then has done nothing yet."""
        return self._cannot_pause(NO_WAIT, limits) if spec.waits else None

    def _wait(self, cannot: ToolOutcome, limits: ToolLimits) -> ToolOutcome:
        """Why the call cannot wait; raises `ApprovalRequired` when it can, after counting it."""
        if refused := self._cannot_pause(cannot, limits):
            return refused
        self.asked += 1
        raise ApprovalRequired

    def _cannot_pause(self, cannot: ToolOutcome, limits: ToolLimits) -> ToolOutcome | None:
        if not self.can_pause:
            return cannot
        return TOO_MANY if self.asked >= limits.max_pending_approvals else None

    def deny(self, call: DecidedCall, refusal: ToolOutcome) -> None:
        """Report a call that was not approved, as a call that failed."""
        code, failed = refusal.error_code, ToolCallStatus.FAILED
        self.emit(ToolCallBegan(call_id=call.call_id, tool=call.tool, again=call.started))
        self.calls.append(ToolCallRecord(call.call_id, call.tool, call.arguments, failed, refusal.text, code, 0))
        self.emit(ToolCallEnded(call_id=call.call_id, tool=call.tool, status=failed, error_code=code))


def _agent_tool(spec: RunTool, state: _RunState, limits: ToolLimits) -> Tool[None]:
    async def call(ctx: RunContext[None], **arguments: Any) -> str:
        call_id = ctx.tool_call_id or f"call-{len(state.calls) + 1}"
        made = ToolCall(call_id=call_id, arguments=dict(arguments), answer=state.answers.get(call_id))
        refusal = state.refusal(spec, ctx, arguments, limits) or state.question(spec, made, limits)
        if refusal is None and spec.waits and call_id not in state.started:
            refusal = state.no_wait(spec, limits)
        state.emit(ToolCallBegan(call_id=call_id, tool=spec.name, again=call_id in state.started))
        started = time.monotonic()
        try:
            if state.stop_requested:
                raise asyncio.CancelledError
            outcome = refusal or await _invoke(
                spec, made, spec.timeout_seconds or limits.tool_timeout_seconds, state.executor
            )
        except asyncio.CancelledError:
            state.emit(
                ToolCallEnded(call_id=call_id, tool=spec.name, status=ToolCallStatus.FAILED, error_code=TOOL_ERROR)
            )
            raise
        if outcome.wait is not None:
            state.waits[call_id] = outcome.wait
            state.asked += 1
            raise ApprovalRequired
        result = cut(outcome.text or (outcome.error_code or ""), limits.result_max_chars)
        status = ToolCallStatus.FAILED if outcome.error_code else ToolCallStatus.SUCCEEDED
        state.calls.append(
            ToolCallRecord(
                call_id=call_id,
                tool=spec.name,
                arguments=dict(arguments),
                status=status,
                result=result,
                error_code=outcome.error_code,
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        )
        state.emit(
            ToolCallEnded(
                call_id=call_id, tool=spec.name, status=status, error_code=outcome.error_code, sources=outcome.sources
            )
        )
        shown = result if status is ToolCallStatus.SUCCEEDED else f"The tool failed ({outcome.error_code}). {result}"
        return tool_result_block(spec.name, shown)

    return Tool.from_schema(call, spec.name, spec.description, dict(spec.parameters), takes_ctx=True)


async def _invoke(spec: RunTool, call: ToolCall, timeout: float, executor: ThreadPoolExecutor) -> ToolOutcome:
    """Run the tool off the event loop, within its timeout. Cancellation propagates to the runner."""
    try:
        context = copy_context()
        return await asyncio.wait_for(
            asyncio.get_running_loop().run_in_executor(executor, lambda: context.run(spec.invoke, call)),
            timeout=timeout,
        )
    except TimeoutError:
        return ToolOutcome.error(TOOL_TIMEOUT)
    except Exception:
        logger.exception("Tool %s raised", spec.name)
        return ToolOutcome.error(TOOL_ERROR)


def _paused(
    result: AgentRunResult[Any], max_calls: int, run: _RunState
) -> tuple[tuple[PendingCall, ...], dict[str, Any] | None]:
    """The calls the loop stopped at and the state to continue from; nothing when the model answered."""
    output = result.output
    if not isinstance(output, DeferredToolRequests):
        return (), None
    calls = tuple(
        PendingCall(
            c.tool_call_id,
            c.tool_name,
            output.validated_args.get(c.tool_call_id) or c.args_as_dict(),
            run.questions.get(c.tool_call_id),
            run.waits.get(c.tool_call_id),
        )
        for c in output.approvals
    )
    state = {
        "messages": ModelMessagesTypeAdapter.dump_python(result.all_messages(), mode="json"),
        "usage": {name: getattr(result.usage, name) for name in USAGE_FIELDS},
        "max_tool_calls": max_calls,
    }
    return calls, state


@dataclass(frozen=True, slots=True)
class _Start:
    """What one part of a run begins with: a question, or the state of a pause and the decisions."""

    prompt: str | None
    history: list[ModelMessage]
    max_calls: int
    usage: RunUsage | None = None
    results: DeferredToolResults | None = None


def _start(request: ModelRequest, limits: ToolLimits) -> _Start:
    if request.resume is None:
        wanted = limits.max_tool_calls if request.max_tool_calls is None else request.max_tool_calls
        max_calls = min(wanted, limits.max_tool_calls)
        history = history_messages(request.history, with_tools=bool(max_calls), summary=request.history_summary)
        return _Start(request.question, history, max_calls)
    return _resumed(request.resume)


def _resumed(resume: AgentResume) -> _Start:
    """Usage goes on from the pause, so the limit on tool calls covers the whole run."""
    answers = {d.call_id: ToolApproved() if d.refusal is None else ToolDenied(d.refusal.text) for d in resume.decisions}
    return _Start(
        prompt=None,
        history=ModelMessagesTypeAdapter.validate_python(resume.state["messages"]),
        max_calls=resume.state["max_tool_calls"],
        usage=RunUsage(**resume.state["usage"]),
        results=DeferredToolResults(approvals=dict(answers)),
    )


def _clear_old_results(request: ModelRequest) -> list[ClearToolResults[None]]:
    """A run with many tool calls can fill the window by itself: the model then keeps only the newest results."""
    if request.context_window is None:
        return []
    return [
        ClearToolResults(max_tokens=int(request.context_window * CLEAR_RESULTS_ABOVE), keep_pairs=KEPT_TOOL_RESULTS)
    ]


def _build_agent(model: Model, request: ModelRequest, tools: list[Tool[None]], max_calls: int) -> Agent[None, Any]:
    async def prepare(ctx: RunContext[None], definitions: list[ToolDefinition]) -> list[ToolDefinition]:
        return [] if ctx.usage.tool_calls >= max_calls else definitions

    agent = Agent(
        capabilities=[PrepareTools(prepare), *_clear_old_results(request)] if max_calls else [],
        model=model,
        instructions=request.system_prompt,
        tools=tools,
        output_type=[str, DeferredToolRequests] if tools and request.can_pause else str,
        deps_type=type(None),
        retries={"tools": max_calls},  # a refused call is answered, not fatal; the call limits still end a loop
    )
    if max_calls:

        @agent.instructions
        def synthesize(ctx: RunContext[None]) -> str:
            if ctx.usage.tool_calls >= max_calls:
                return "Tool budget exhausted. Answer immediately from the gathered tool results."
            return ""

    return agent


class PydanticAIChatRunner:
    def __init__(self, model_factory: ModelFactory, outbound: OutboundHttp, limits: ToolLimits | None = None) -> None:
        self._model_factory = model_factory
        self._outbound = outbound
        self._limits = limits or ToolLimits()

    def run(self, request: ModelRequest, sink: Callable[[RunnerEvent], bool]) -> ModelResult:
        state = _RunState(sink, request)
        try:
            return asyncio.run(self._run(request, state))
        except UsageLimitExceeded as error:
            raise ToolLimitReachedError(tuple(state.calls), _usage(state.usage)) from error
        except RunTimedOut as error:
            raise ChatModelError(classify_model_error(error), tuple(state.calls), _usage(error.usage)) from error
        except RunCancelled as error:
            if state.stop_requested:
                return ModelResult(usage=_usage(error.usage), completed=False, tool_calls=tuple(state.calls))
            raise ChatModelError(classify_model_error(error), tuple(state.calls), _usage(error.usage)) from error
        except (ModelAPIError, AgentRunError, TimeoutError, OSError, OutboundRefusedError) as error:
            raise ChatModelError(classify_model_error(error), tuple(state.calls), _usage(state.usage)) from error
        finally:
            # asyncio.run joins its default executor. A running sync tool may outlive Stop.
            state.executor.shutdown(wait=False, cancel_futures=True)

    async def _run(self, request: ModelRequest, state: _RunState) -> ModelResult:
        poll = asyncio.create_task(state.poll(request.should_stop)) if request.should_stop else None
        try:
            return await self._stream(request, state)
        finally:
            if poll:
                poll.cancel()
                with suppress(asyncio.CancelledError):
                    await poll

    async def _stream(self, request: ModelRequest, state: _RunState) -> ModelResult:
        limits = self._limits
        async with self._outbound.async_client() as http_client:
            model = self._model_factory(request.provider, request.model, dict(request.credentials), http_client)
            start = _start(request, limits)
            state.usage = start.usage or state.usage
            max_calls = start.max_calls
            tools = [_agent_tool(spec, state, limits) for spec in request.tools] if max_calls else []

            agent = _build_agent(model, request, tools, max_calls)
            usage_limits = UsageLimits(request_limit=max_calls + 1, tool_calls_limit=max_calls)
            for decision in request.resume.decisions if request.resume else ():
                if decision.refusal is not None:
                    state.deny(decision, decision.refusal)
            model_settings = _model_settings(request)
            timeout = request.timeout_seconds if request.timeout_seconds is not None else limits.run_timeout_seconds
            pending, agent_state = (), None
            async with agent.run_stream_events(
                start.prompt,
                message_history=start.history,
                deferred_tool_results=start.results,
                model_settings=model_settings,
                usage=state.usage,
                cancellation_token=state.token,
                usage_limits=usage_limits,
                timeout=timeout,
            ) as events:
                completed = False
                async for event in events:
                    if isinstance(event, AgentRunResultEvent):
                        pending, agent_state = _paused(event.result, max_calls, state)
                        completed = not pending
                        break
                    if isinstance(event, FunctionToolCallEvent) and event.args_valid is False:
                        record = _refused(event, {tool.name for tool in tools})
                        state.calls.append(record)
                        state.emit(ToolCallRefused(record))
                    text = _text_of(event)
                    if text:
                        state.emit(TextChunk(text=text))
                    if state.stop_requested:
                        events.cancel()
                        break
                usage = _usage(events.usage)
        return ModelResult(
            usage=usage, completed=completed, tool_calls=tuple(state.calls), pending=pending, state=agent_state
        )


def _model_settings(request: ModelRequest) -> ModelSettings | None:
    settings: ModelSettings = {}
    if request.temperature is not None:
        settings["temperature"] = request.temperature
    if request.max_tokens is not None:
        settings["max_tokens"] = request.max_tokens
    return settings or None
