"""Cohere-compatible rerank plugin and RerankService against a mock HTTP transport."""

import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from uuid import uuid4

import httpx
import pytest

from adapters.vector_store.pgvector_index import to_adjacent_tsquery_literal, to_tsvector_literal
from enums.providers import EmbeddingAvailability
from libs.caller import WorkspaceId
from providers.registry import RerankPluginRegistry
from providers.rerank.cohere_compatible import openai_compatible_rerank_plugin, openrouter_rerank_plugin
from services.knowledge.contracts import DocumentId, KnowledgeBaseId, SegmentId
from services.retrieval.contracts import RerankError, RerankRequest, RetrievedChunk
from services.retrieval.rerank import RerankService

WS = WorkspaceId(uuid4())
KB = KnowledgeBaseId(uuid4())


class _FakeOutbound:
    def __init__(self, handler: Callable[[httpx.Request], httpx.Response]) -> None:
        self._handler = handler

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self._handler))

    def async_client(self) -> httpx.AsyncClient:
        raise NotImplementedError


class _FakeCreds:
    def __init__(self, values: dict[str, dict[str, str]]) -> None:
        self._values = values

    def get(self, workspace_id: WorkspaceId, provider: str) -> Mapping[str, str] | None:
        del workspace_id
        return self._values.get(provider)

    def configured(self, workspace_id: WorkspaceId) -> set[str]:
        del workspace_id
        return set(self._values)


def _chunk(text: str, score: float = 0.5) -> RetrievedChunk:
    return RetrievedChunk(
        knowledge_base_id=KB,
        document_id=DocumentId(uuid4()),
        document_name="book.pdf",
        segment_id=SegmentId(uuid4()),
        content=text,
        position=1,
        page=1,
        score=score,
        vector_score=score,
        keyword_score=None,
    )


def test_openrouter_rerank_plugin_sends_cohere_schema_and_reorders() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "results": [
                    {"index": 1, "relevance_score": 0.94},
                    {"index": 0, "relevance_score": 0.21},
                ]
            },
        )

    outbound = _FakeOutbound(handler)
    service = RerankService(
        plugins=RerankPluginRegistry([openrouter_rerank_plugin(outbound), openai_compatible_rerank_plugin(outbound)]),
        credentials=_FakeCreds({"openrouter": {"api_key": "sk-or-test"}}),
    )

    assert service.availability(WS, "openrouter") is EmbeddingAvailability.READY
    assert service.availability(WS, "openai") is EmbeddingAvailability.NOT_CONFIGURED
    assert service.availability(WS, "unknown") is EmbeddingAvailability.UNSUPPORTED

    reordered = service.rerank(
        RerankRequest(WS, "openrouter", "cohere/rerank-v3.5", "Huyết Luyện Tử", [_chunk("a"), _chunk("b")], 2)
    )
    assert [c.content for c in reordered] == ["b", "a"]
    assert [c.score for c in reordered] == [pytest.approx(0.94), pytest.approx(0.21)]
    assert seen[0].url == httpx.URL("https://openrouter.ai/api/v1/rerank")
    assert seen[0].headers["Authorization"] == "Bearer sk-or-test"


def test_the_reranker_reads_the_section_name_with_the_text() -> None:
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"results": [{"index": 0, "relevance_score": 0.9}]})

    service = RerankService(
        plugins=RerankPluginRegistry([openrouter_rerank_plugin(_FakeOutbound(handler))]),
        credentials=_FakeCreds({"openrouter": {"api_key": "k"}}),
    )
    chunk = replace(_chunk("The fee is 8%."), heading="Article 7")

    [ranked] = service.rerank(RerankRequest(WS, "openrouter", "cohere/rerank-v3.5", "fee", [chunk], 1))

    assert bodies[0]["documents"] == ["Article 7\nThe fee is 8%."]
    assert (ranked.heading, ranked.content) == ("Article 7", "The fee is 8%.")


def test_rerank_plugin_raises_on_http_error_or_bad_index() -> None:
    bad_http = openrouter_rerank_plugin(_FakeOutbound(lambda req: httpx.Response(503)))
    with pytest.raises(RerankError, match="HTTP 503"):
        bad_http.rerank({"api_key": "k"}, "cohere/rerank-v3.5", "q", ["a"], 1)

    bad_index = openrouter_rerank_plugin(
        _FakeOutbound(lambda req: httpx.Response(200, json={"results": [{"index": 9, "relevance_score": 0.8}]}))
    )
    with pytest.raises(RerankError, match="out-of-range"):
        bad_index.rerank({"api_key": "k"}, "cohere/rerank-v3.5", "q", ["a"], 1)


def test_openai_compatible_rerank_requires_custom_base_url() -> None:
    outbound = _FakeOutbound(lambda req: httpx.Response(200, json={"results": []}))
    plugins = RerankPluginRegistry([openrouter_rerank_plugin(outbound), openai_compatible_rerank_plugin(outbound)])

    stock = RerankService(plugins=plugins, credentials=_FakeCreds({"openai": {"api_key": "sk-test"}}))
    assert stock.availability(WS, "openai") is EmbeddingAvailability.NOT_CONFIGURED

    explicit_stock = RerankService(
        plugins=plugins,
        credentials=_FakeCreds({"openai": {"api_key": "sk-test", "base_url": "https://api.openai.com/v1"}}),
    )
    assert explicit_stock.availability(WS, "openai") is EmbeddingAvailability.NOT_CONFIGURED

    custom = RerankService(
        plugins=plugins,
        credentials=_FakeCreds({"openai": {"api_key": "sk-test", "base_url": "https://rerank.example.com/v1"}}),
    )
    assert custom.availability(WS, "openai") is EmbeddingAvailability.READY


def test_positional_tsvector_and_adjacent_tsquery_literals() -> None:
    assert to_tsvector_literal(["lôi", "đội", "nói", "lôi", "đội"]) == "'lôi':1,4 'nói':3 'đội':2,5"
    assert to_adjacent_tsquery_literal(["huyết", "luyện", "tử"]) == "('huyết' <-> 'luyện') | ('luyện' <-> 'tử')"
    assert to_adjacent_tsquery_literal(["single"]) is None
