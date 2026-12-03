"""The Pydantic AI runner streams text, stops on request, and translates failures. No network."""

import pytest
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.models.function import FunctionModel

from adapters.agent_runtime.pydantic_ai_runner import PydanticAIChatRunner
from enums.providers import ProviderErrorKind
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.chat.contracts import ChatModelError, ModelRequest, Turn
from tests.fakes.chat import scripted_model

OUTBOUND = GuardedOutboundHttp(OutboundPolicy())
REQUEST = ModelRequest(
    provider="p", model="m", credentials={}, system_prompt="Be brief.", history=[Turn("Hi", "Hello")], question="Q?"
)


def test_streams_all_chunks_and_reports_usage() -> None:
    received: list[str] = []
    runner = PydanticAIChatRunner(scripted_model(["One", " two", " three"]), OUTBOUND)

    result = runner.stream(REQUEST, lambda text: received.append(text) is None)

    assert "".join(received) == "One two three"
    assert result.completed
    assert result.usage.output_tokens > 0


def test_stops_when_the_callback_asks() -> None:
    received: list[str] = []
    runner = PydanticAIChatRunner(scripted_model(["One", " two", " three"]), OUTBOUND)

    result = runner.stream(REQUEST, lambda text: received.append(text) is None and len(received) < 1)

    assert not result.completed
    assert len(received) == 1


def test_provider_errors_become_chat_model_errors() -> None:
    async def failing(messages, info):  # pragma: no cover - the error is raised before any chunk
        raise ModelHTTPError(status_code=429, model_name="m")
        yield ""

    runner = PydanticAIChatRunner(lambda *_: FunctionModel(stream_function=failing), OUTBOUND)

    with pytest.raises(ChatModelError) as caught:
        runner.stream(REQUEST, lambda text: True)
    assert caught.value.kind is ProviderErrorKind.RATE_LIMIT
