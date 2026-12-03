"""Embedding plugins against recorded provider responses. No network: requests go to a mock transport."""

import json
from collections.abc import Callable

import httpx
import pytest

from enums.providers import EmbeddingPurpose, ProviderErrorKind
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from providers.embedding.openai import OpenAIEmbeddingPlugin
from providers.embedding.openrouter import OpenRouterEmbeddingPlugin
from providers.registry import EmbeddingPluginRegistry, builtin_embedding_plugins
from services.embeddings.contracts import EmbeddingError

# Shape of an OpenAI `POST /v1/embeddings` response (vectors shortened).
RECORDED = {
    "object": "list",
    "data": [
        {"object": "embedding", "index": 0, "embedding": [0.1, 0.2, 0.3]},
        {"object": "embedding", "index": 1, "embedding": [0.3, 0.2, 0.1]},
    ],
    "model": "text-embedding-3-small",
    "usage": {"prompt_tokens": 11, "total_tokens": 11},
}


class MockOutbound:
    """`OutboundHttp` whose async client answers from `handler` and remembers requests."""

    def __init__(self, handler: Callable[[httpx.Request], httpx.Response]) -> None:
        self.requests: list[httpx.Request] = []

        def record(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return handler(request)

        self._transport = httpx.MockTransport(record)

    def client(self) -> httpx.Client:
        raise NotImplementedError

    def async_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=self._transport)


def answer(status: int, body: object) -> Callable[[httpx.Request], httpx.Response]:
    return lambda request: httpx.Response(status, json=body)


@pytest.mark.parametrize(
    ("plugin_class", "expected_url"),
    [
        (OpenAIEmbeddingPlugin, "https://api.openai.com/v1/embeddings"),
        (OpenRouterEmbeddingPlugin, "https://openrouter.ai/api/v1/embeddings"),
    ],
)
def test_embeds_a_batch_and_reports_tokens(plugin_class: type, expected_url: str) -> None:
    outbound = MockOutbound(answer(200, RECORDED))

    result = plugin_class(outbound).embed(
        {"api_key": "sk-test"}, "text-embedding-3-small", ["a", "b"], EmbeddingPurpose.DOCUMENT
    )

    assert result.vectors == [[0.1, 0.2, 0.3], [0.3, 0.2, 0.1]]
    assert result.input_tokens == 11
    [request] = outbound.requests
    assert str(request.url) == expected_url
    assert json.loads(request.content)["input"] == ["a", "b"]
    assert request.headers["authorization"] == "Bearer sk-test"


@pytest.mark.parametrize(
    ("status", "body", "kind"),
    [
        (
            401,
            {"error": {"message": "bad key", "type": "invalid_request_error", "code": "invalid_api_key"}},
            ProviderErrorKind.AUTH,
        ),
        (
            429,
            {"error": {"message": "slow down", "type": "requests", "code": "rate_limit_exceeded"}},
            ProviderErrorKind.RATE_LIMIT,
        ),
        (
            429,
            {"error": {"message": "no credit", "type": "insufficient_quota", "code": "insufficient_quota"}},
            ProviderErrorKind.QUOTA,
        ),
        (
            400,
            {"error": {"message": "bad model", "type": "invalid_request_error", "code": None}},
            ProviderErrorKind.INVALID_REQUEST,
        ),
        (503, {"error": {"message": "down", "type": "server_error", "code": None}}, ProviderErrorKind.UNAVAILABLE),
    ],
)
def test_provider_errors_keep_their_category(status: int, body: object, kind: ProviderErrorKind) -> None:
    plugin = OpenAIEmbeddingPlugin(MockOutbound(answer(status, body)))

    with pytest.raises(EmbeddingError) as raised:
        plugin.embed({"api_key": "sk-test"}, "m", ["a"], EmbeddingPurpose.QUERY)
    assert raised.value.kind is kind


def test_a_base_url_on_an_internal_address_is_blocked() -> None:
    plugin = OpenAIEmbeddingPlugin(GuardedOutboundHttp(OutboundPolicy()))

    with pytest.raises(EmbeddingError) as raised:
        plugin.embed(
            {"api_key": "sk-test", "base_url": "http://169.254.169.254/v1"}, "m", ["a"], EmbeddingPurpose.QUERY
        )
    assert raised.value.kind is ProviderErrorKind.BLOCKED_ADDRESS


def test_registry_has_openai_and_openrouter_and_refuses_duplicates() -> None:
    outbound = GuardedOutboundHttp(OutboundPolicy())
    registry = EmbeddingPluginRegistry(builtin_embedding_plugins(outbound))

    assert [p.manifest.name for p in registry.all()] == ["openai", "openrouter"]
    assert registry.find("anthropic") is None
    with pytest.raises(ValueError, match="duplicate"):
        EmbeddingPluginRegistry([OpenAIEmbeddingPlugin(outbound), OpenAIEmbeddingPlugin(outbound)])
