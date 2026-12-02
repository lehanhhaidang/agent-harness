"""Run a chat turn on Pydantic AI and stream its text.

The runner is called from a synchronous worker, so it runs the async agent in
its own event loop. A fresh model (and provider client) is built for every run,
so no client is shared across event loops.
"""

import asyncio
from collections.abc import AsyncIterator, Callable

from pydantic_ai import Agent
from pydantic_ai.exceptions import AgentRunError, ModelAPIError
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, UserPromptPart
from pydantic_ai.messages import ModelRequest as AgentRequest
from pydantic_ai.models import Model
from pydantic_ai.usage import UsageLimits

from providers.model.base import classify_model_error
from services.chat.contracts import ChatModelError, ModelRequest, ModelResult, Turn
from services.chat.events import Usage

ModelFactory = Callable[[str, str, dict[str, str]], Model]
"""(provider, model id, credentials) → Pydantic AI model."""

REQUEST_LIMIT = 1
RUN_TIMEOUT_SECONDS = 120.0


def _history(turns: list[Turn]) -> list[ModelMessage]:
    pairs = (
        (AgentRequest(parts=[UserPromptPart(content=t.query)]), ModelResponse(parts=[TextPart(content=t.answer)]))
        for t in turns
    )
    return [message for pair in pairs for message in pair]


class PydanticAIChatRunner:
    def __init__(self, model_factory: ModelFactory) -> None:
        self._model_factory = model_factory

    def stream(self, request: ModelRequest, on_delta: Callable[[str], bool]) -> ModelResult:
        try:
            return asyncio.run(self._stream(request, on_delta))
        except (ModelAPIError, AgentRunError, TimeoutError, OSError) as error:
            raise ChatModelError(classify_model_error(error)) from error

    async def _stream(self, request: ModelRequest, on_delta: Callable[[str], bool]) -> ModelResult:
        model = self._model_factory(request.provider, request.model, dict(request.credentials))
        agent = Agent(model, instructions=request.system_prompt)
        async with agent.run_stream(
            request.question,
            message_history=_history(request.history),
            usage_limits=UsageLimits(request_limit=REQUEST_LIMIT),
            timeout=RUN_TIMEOUT_SECONDS,
        ) as result:
            completed = await _forward(result.stream_text(delta=True), on_delta)
            usage = result.usage
        return ModelResult(
            completed=completed,
            usage=Usage(
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read_tokens=usage.cache_read_tokens,
                cache_write_tokens=usage.cache_write_tokens,
            ),
        )


async def _forward(chunks: AsyncIterator[str], on_delta: Callable[[str], bool]) -> bool:
    """Send chunks to `on_delta`; return False as soon as it asks to stop."""
    async for chunk in chunks:
        if chunk and not on_delta(chunk):
            return False
    return True
