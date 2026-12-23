"""The "Agent Harness" provider: metering, refusals, and what it hides of the real provider."""

import asyncio
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from uuid import uuid4

import httpx
import pytest
from pydantic_ai import Agent
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models import Model
from pydantic_ai.models.function import AgentInfo, FunctionModel

from enums.providers import ManagedModelKind, ProviderErrorKind
from libs.caller import WorkspaceId
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from providers.managed import ManagedModelPlugin, ManagedRerankPlugin
from providers.model.base import classify_model_error
from providers.model.openai import OpenAIModelPlugin
from providers.registry import RerankPluginRegistry
from services.managed_models.contracts import ManagedCall, ManagedModelRefusedError
from services.retrieval.contracts import RerankError, RerankPluginManifest

WS = WorkspaceId(uuid4())
REFERENCE = {"workspace_id": str(WS)}
OUTBOUND = GuardedOutboundHttp(OutboundPolicy())


@dataclass
class Gate:
    out_of_tokens: bool = False
    recorded: list[tuple[str, int, int]] = field(default_factory=list)

    def open(self, workspace_id: WorkspaceId, kind: ManagedModelKind, alias: str) -> ManagedCall:
        if (workspace_id, alias) != (WS, "Fast"):
            raise ManagedModelRefusedError(ProviderErrorKind.INVALID_REQUEST, "gone")
        return ManagedCall(workspace_id, alias, "openai", "gpt-real", {"api_key": "sk-secret"})

    def require_tokens(self, workspace_id: WorkspaceId) -> None:
        if self.out_of_tokens:
            raise ManagedModelRefusedError(ProviderErrorKind.QUOTA, "used up")

    def record(self, call: ManagedCall, input_tokens: int, output_tokens: int) -> None:
        self.recorded.append((call.alias, input_tokens, output_tokens))


class RealPlugin(OpenAIModelPlugin):
    def __init__(self, model: Model) -> None:
        super().__init__(OUTBOUND)
        self._model = model

    def build_model(self, credentials: Mapping[str, str], model: str, http_client: httpx.AsyncClient) -> Model:
        assert (credentials["api_key"], model) == ("sk-secret", "gpt-real")
        return self._model


def failing(status: int, body: object) -> FunctionModel:
    def refuse(_: list[ModelMessage], __: AgentInfo) -> ModelResponse:
        raise ModelHTTPError(status, "gpt-real", body)

    return FunctionModel(refuse)


async def words(_: list[ModelMessage], __: AgentInfo) -> AsyncIterator[str]:
    yield "One "
    yield "two."


WORKING = FunctionModel(lambda *_: ModelResponse(parts=[TextPart("Fine.")]), stream_function=words)


def lent(real: Model, gate: Gate, alias: str = "Fast") -> Model:
    plugin = ManagedModelPlugin(OUTBOUND, {"openai": RealPlugin(real)}, gate)
    return plugin.build_model(REFERENCE, alias, httpx.AsyncClient())


def test_both_ways_of_calling_are_recorded_under_the_alias() -> None:
    gate = Gate()
    model = lent(WORKING, gate)

    async def stream() -> str:
        async with Agent(model).run_stream("Hi") as result:
            return await result.get_output()

    assert Agent(model).run_sync("Hi").output == "Fine."
    assert asyncio.run(stream()) == "One two."

    assert model.model_name == "Fast"
    assert [alias for alias, *_ in gate.recorded] == ["Fast", "Fast"]
    assert all(sent > 0 and received > 0 for _, sent, received in gate.recorded)


@pytest.mark.parametrize(("gate", "alias"), [(Gate(out_of_tokens=True), "Fast"), (Gate(), "Gone")])
def test_a_refused_call_never_reaches_the_provider(gate: Gate, alias: str) -> None:
    def unreachable(*_: object) -> ModelResponse:
        raise AssertionError("called")

    with pytest.raises(ModelHTTPError) as caught:
        Agent(lent(FunctionModel(unreachable), gate, alias)).run_sync("Hi")

    expected = ProviderErrorKind.QUOTA if gate.out_of_tokens else ProviderErrorKind.INVALID_REQUEST
    assert classify_model_error(caught.value) is expected
    assert gate.recorded == []


@pytest.mark.parametrize(
    ("status", "body", "kind"),
    [
        (401, "Incorrect key sk-sec***ret", ProviderErrorKind.AUTH),
        (429, "insufficient_quota for gpt-real", ProviderErrorKind.QUOTA),
        (429, "slow down gpt-real", ProviderErrorKind.RATE_LIMIT),
        (404, "gpt-real does not exist", ProviderErrorKind.INVALID_REQUEST),
        (500, "gpt-real is down", ProviderErrorKind.UNAVAILABLE),
    ],
)
def test_a_provider_error_keeps_only_its_category(status: int, body: str, kind: ProviderErrorKind) -> None:
    with pytest.raises(ModelHTTPError) as caught:
        Agent(lent(failing(status, body), Gate())).run_sync("Hi")

    assert classify_model_error(caught.value) is kind
    assert "gpt-real" not in str(caught.value)
    assert "sk-" not in str(caught.value)


def test_a_rerank_error_does_not_show_the_address() -> None:
    class Failing:
        manifest = RerankPluginManifest(name="openai", label="OpenAI", description="")

        def rerank(self, *_: object) -> Sequence[tuple[int, float]]:
            raise RerankError("Rerank request failed: https://internal.example/v1/rerank")

    plugin = ManagedRerankPlugin(RerankPluginRegistry([Failing()]), Gate())  # pyrefly: ignore[bad-argument-type]

    with pytest.raises(RerankError) as caught:
        plugin.rerank(REFERENCE, "Fast", "q", ["d"], 1)

    assert "internal.example" not in str(caught.value)
