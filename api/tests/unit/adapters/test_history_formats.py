"""Earlier tool calls reach every built-in provider in its own format, without a key (spec P4-15)."""

import json
from typing import Any

import httpx
import httpx2
import pytest
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.providers.anthropic import AnthropicProvider

from adapters.agent_runtime.pydantic_ai_runner import PydanticAIChatRunner
from adapters.agent_runtime.tokens import estimate_tokens
from enums.chat import ToolCallStatus
from enums.providers import ProviderErrorKind
from providers.registry import PluginCatalog, builtin_model_plugins
from services.chat.contracts import ChatModelError, ModelRequest, RunTool, ToolCallRecord, ToolOutcome, Turn
from tests.fakes.tools import MockOutbound

CALL = ToolCallRecord(
    call_id="toolu_from|another provider",
    tool="list_jobs",
    arguments={"limit": 3},
    status=ToolCallStatus.SUCCEEDED,
    result="Job 3 pays 20",
    error_code=None,
    latency_ms=1,
)
TOOL = RunTool(name="list_jobs", description="Jobs.", parameters={"type": "object"}, invoke=lambda _: ToolOutcome("ok"))


class CapturingOutbound(MockOutbound):
    """Keeps the body of the model request, then refuses it."""

    def __init__(self, error: dict[str, Any] | None = None) -> None:
        super().__init__(lambda _: httpx.Response(400))
        self.error = error or {"message": "no"}
        self.bodies: list[dict[str, Any]] = []

    def async_client(self) -> httpx.AsyncClient:
        def refuse(request: httpx.Request) -> httpx.Response:
            self.bodies.append(json.loads(request.content))
            return httpx.Response(400, json={"error": self.error})

        return httpx.AsyncClient(transport=httpx.MockTransport(refuse))


def history_request(provider: str, credentials: dict[str, str], tools: tuple[RunTool, ...] = (TOOL,)) -> ModelRequest:
    return ModelRequest(
        provider=provider,
        model="vendor/some-model",
        credentials={"api_key": "test", **credentials},
        system_prompt="Be brief.",
        history_summary="The user is called An.",
        history=[Turn("List jobs", "Here are 3 jobs.", (CALL,))],
        question="What does the third one pay?",
        tools=tools,
        max_tool_calls=5 if tools else 0,
    )


def sent(provider: str, credentials: dict[str, str], tools: tuple[RunTool, ...] = (TOOL,)) -> dict[str, Any]:
    outbound = CapturingOutbound()
    runner = PydanticAIChatRunner(PluginCatalog(builtin_model_plugins(outbound)).build_model, outbound)
    with pytest.raises(ChatModelError):
        runner.run(history_request(provider, credentials, tools), lambda _: True)
    return outbound.bodies[0]


def test_openai_responses_gets_the_call_and_its_result() -> None:
    items = sent("openai", {})["input"]

    asked = next(item for item in items if item.get("type") == "function_call")
    result = next(item for item in items if item.get("type") == "function_call_output")
    assert (asked["name"], json.loads(asked["arguments"])) == ("list_jobs", {"limit": 3})
    assert asked["call_id"] == result["call_id"] == "h0_0"
    assert "Job 3 pays 20" in str(result["output"])


@pytest.mark.parametrize(
    ("provider", "credentials"), [("openrouter", {}), ("openai", {"base_url": "https://llm.example.com/v1"})]
)
def test_chat_completions_gets_the_call_and_its_result(provider: str, credentials: dict[str, str]) -> None:
    messages = sent(provider, credentials)["messages"]

    asked = next(message for message in messages if message.get("tool_calls"))
    result = next(message for message in messages if message["role"] == "tool")
    assert asked["tool_calls"][0]["id"] == result["tool_call_id"] == "h0_0"
    assert "Job 3 pays 20" in str(result["content"])


def test_anthropic_gets_the_call_and_its_result() -> None:
    """The plugin's own client would reach the real API (its SDK takes no guarded client), so this one is refused."""
    bodies: list[dict[str, Any]] = []

    def refuse(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        return httpx2.Response(400, json={"error": {"message": "no"}})

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(refuse))
    model = AnthropicModel("claude-haiku-5-5", provider=AnthropicProvider(api_key="test", http_client=client))
    with pytest.raises(ChatModelError):
        PydanticAIChatRunner(lambda *_: model, CapturingOutbound()).run(
            history_request("anthropic", {}), lambda _: True
        )

    blocks = [
        block
        for message in bodies[0]["messages"]
        if isinstance(message["content"], list)
        for block in message["content"]
    ]

    assert bodies[0]["messages"][0]["role"] == "user"
    assert "The user is called An." in str(bodies[0]["messages"][0]["content"])
    asked = next(block for block in blocks if block["type"] == "tool_use")
    result = next(block for block in blocks if block["type"] == "tool_result")
    assert asked["id"] == result["tool_use_id"] == "h0_0"
    assert "Job 3 pays 20" in str(result["content"])


@pytest.mark.parametrize("provider", ["openai", "openrouter"])
def test_the_summary_is_sent_as_the_first_user_message_not_as_instructions(provider: str) -> None:
    body = sent(provider, {})
    messages = [m for m in body.get("input", body.get("messages")) if m.get("role") not in {"system", "developer"}]

    assert messages[0]["role"] == "user"
    assert "The user is called An." in str(messages[0]["content"])
    assert "The user is called An." not in str(body.get("instructions"))


def test_a_run_without_tools_sends_no_tool_messages() -> None:
    assert all(item.get("type") != "function_call" for item in sent("openai", {}, tools=())["input"])


def test_dense_scripts_count_higher_than_english() -> None:
    assert estimate_tokens("word " * 100) < estimate_tokens("漢字漢字漢" * 100)


@pytest.mark.parametrize(
    ("provider", "credentials", "error"),
    [
        ("openai", {}, {"code": "context_length_exceeded", "message": "Your input exceeds the context window."}),
        (
            "openai",
            {"base_url": "https://llm.example.com/v1"},
            {"message": "This model's maximum context length is 8192 tokens. However, you requested 9000 tokens."},
        ),
        (
            "openrouter",
            {},
            {"code": 400, "message": "This endpoint's maximum context length is 8192 tokens. You requested 9000."},
        ),
    ],
)
def test_a_prompt_that_is_too_long_is_recognized(
    provider: str, credentials: dict[str, str], error: dict[str, Any]
) -> None:
    outbound = CapturingOutbound(error)
    runner = PydanticAIChatRunner(PluginCatalog(builtin_model_plugins(outbound)).build_model, outbound)

    with pytest.raises(ChatModelError) as raised:
        runner.run(history_request(provider, credentials), lambda _: True)

    assert raised.value.kind is ProviderErrorKind.CONTEXT_TOO_LONG
