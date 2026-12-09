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
"""

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic_ai import Agent, AgentRunResultEvent, RunContext, Tool
from pydantic_ai.exceptions import AgentRunError, ModelAPIError, UsageLimitExceeded
from pydantic_ai.messages import (
    FunctionToolCallEvent,
    ModelMessage,
    ModelResponse,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    UserPromptPart,
)
from pydantic_ai.messages import ModelRequest as AgentRequest
from pydantic_ai.models import Model
from pydantic_ai.usage import RunUsage, UsageLimits

from domain.prompts.tool_results import cut, tool_result_block
from enums.chat import ToolCallStatus
from enums.tools import ToolErrorCode
from libs.outbound_http import OutboundHttp, OutboundRefusedError
from providers.model.base import classify_model_error
from services.chat.contracts import (
    ChatModelError,
    ModelRequest,
    ModelResult,
    RunnerEvent,
    RunTool,
    TextChunk,
    ToolCall,
    ToolCallBegan,
    ToolCallEnded,
    ToolCallRecord,
    ToolLimitReachedError,
    ToolOutcome,
    Turn,
)
from services.chat.events import Usage

logger = logging.getLogger(__name__)

ModelFactory = Callable[[str, str, dict[str, str], httpx.AsyncClient], Model]
"""(provider, model id, credentials, HTTP client) → Pydantic AI model."""

TOOL_ERROR = "tool_error"
TOOL_TIMEOUT = "tool_timeout"
MAX_RECORDED_NAME = 128
APPROVAL_TEXT = "This action needs approval, which cannot be asked for yet. It was not done; tell the user."


@dataclass(frozen=True, slots=True)
class ToolLimits:
    run_timeout_seconds: float = 300.0
    tool_timeout_seconds: float = 30.0
    max_tool_calls: int = 10
    result_max_chars: int = 20_000


def _history(turns: list[Turn]) -> list[ModelMessage]:
    pairs = (
        (AgentRequest(parts=[UserPromptPart(content=t.query)]), ModelResponse(parts=[TextPart(content=t.answer)]))
        for t in turns
    )
    return [message for pair in pairs for message in pair]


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
        arguments=event.part.args if isinstance(event.part.args, dict) else {"raw": str(event.part.args or "")},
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

    def __init__(self, sink: Callable[[RunnerEvent], bool]) -> None:
        self.sink = sink
        self.stop_requested = False
        self.calls: list[ToolCallRecord] = []

    def emit(self, event: RunnerEvent) -> None:
        if not self.sink(event):
            self.stop_requested = True


def _agent_tool(spec: RunTool, state: _RunState, limits: ToolLimits) -> Tool[None]:
    async def call(ctx: RunContext[None], **arguments: Any) -> str:
        call_id = ctx.tool_call_id or f"call-{len(state.calls) + 1}"
        state.emit(ToolCallBegan(call_id=call_id, tool=spec.name))
        started = time.monotonic()
        if spec.needs_approval is not None and spec.needs_approval(arguments):
            outcome = ToolOutcome.error(ToolErrorCode.APPROVAL_NOT_AVAILABLE, APPROVAL_TEXT)
        else:
            outcome = await _invoke(
                spec,
                ToolCall(call_id=call_id, arguments=dict(arguments)),
                spec.timeout_seconds or limits.tool_timeout_seconds,
            )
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


async def _invoke(spec: RunTool, call: ToolCall, timeout: float) -> ToolOutcome:
    """Run the tool off the event loop, within its timeout; never raises."""
    try:
        return await asyncio.wait_for(asyncio.to_thread(spec.invoke, call), timeout=timeout)
    except TimeoutError:
        return ToolOutcome.error(TOOL_TIMEOUT)
    except Exception:
        logger.exception("Tool %s raised", spec.name)
        return ToolOutcome.error(TOOL_ERROR)


class PydanticAIChatRunner:
    def __init__(self, model_factory: ModelFactory, outbound: OutboundHttp, limits: ToolLimits | None = None) -> None:
        self._model_factory = model_factory
        self._outbound = outbound
        self._limits = limits or ToolLimits()

    def run(self, request: ModelRequest, sink: Callable[[RunnerEvent], bool]) -> ModelResult:
        state = _RunState(sink)
        try:
            return asyncio.run(self._run(request, state))
        except UsageLimitExceeded as error:
            raise ToolLimitReachedError(tuple(state.calls), Usage()) from error
        except (ModelAPIError, AgentRunError, TimeoutError, OSError, OutboundRefusedError) as error:
            raise ChatModelError(classify_model_error(error)) from error

    async def _run(self, request: ModelRequest, state: _RunState) -> ModelResult:
        limits = self._limits
        async with self._outbound.async_client() as http_client:
            model = self._model_factory(request.provider, request.model, dict(request.credentials), http_client)
            wanted = limits.max_tool_calls if request.max_tool_calls is None else request.max_tool_calls
            max_calls = min(wanted, limits.max_tool_calls)
            tools = [_agent_tool(spec, state, limits) for spec in request.tools] if max_calls else []
            agent = Agent(
                model,
                instructions=request.system_prompt,
                tools=tools,
                output_type=str,
                deps_type=type(None),
                retries={"tools": max_calls},  # a refused call is answered, not fatal; the call limits still end a loop
            )
            usage_limits = UsageLimits(request_limit=max_calls + 1, tool_calls_limit=max_calls)
            async with agent.run_stream_events(
                request.question,
                message_history=_history(request.history),
                usage_limits=usage_limits,
                timeout=limits.run_timeout_seconds,
            ) as events:
                completed = False
                async for event in events:
                    if isinstance(event, AgentRunResultEvent):
                        completed = True
                        break
                    if isinstance(event, FunctionToolCallEvent) and event.args_valid is False:
                        state.calls.append(_refused(event, {tool.name for tool in tools}))
                    text = _text_of(event)
                    if text:
                        state.emit(TextChunk(text=text))
                    if state.stop_requested:
                        events.cancel()
                        break
                usage = _usage(events.usage)
        return ModelResult(usage=usage, completed=completed, tool_calls=tuple(state.calls))
