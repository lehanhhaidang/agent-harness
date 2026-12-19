"""Cohere-compatible `/rerank` plugin (Cohere v3.5, Jina v2/v3, OpenRouter, and self-hosted TEI/vLLM BGE-M3).

Calls go through the guarded `OutboundHttp` client so admin-configured base URLs cannot reach
disallowed internal addresses.
"""

import math
from collections.abc import Mapping, Sequence
from typing import Any

import httpx

from libs.outbound_http import OutboundHttp, OutboundRefusedError
from services.retrieval.contracts import RerankError, RerankPluginManifest

RERANK_TIMEOUT_SECONDS = 15.0
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENAI_DEFAULT_BASE_URL = "https://api.openai.com/v1"


class CohereCompatibleRerankPlugin:
    def __init__(
        self,
        outbound: OutboundHttp,
        manifest: RerankPluginManifest,
        *,
        default_base_url: str,
        rerank_path: str = "/rerank",
        timeout_seconds: float = RERANK_TIMEOUT_SECONDS,
    ) -> None:
        self._outbound = outbound
        self._manifest = manifest
        self._default_base_url = default_base_url
        self._rerank_path = rerank_path
        self._timeout_seconds = timeout_seconds

    @property
    def manifest(self) -> RerankPluginManifest:
        return self._manifest

    def rerank(
        self,
        credentials: Mapping[str, str],
        model: str,
        query: str,
        documents: Sequence[str],
        top_n: int,
    ) -> list[tuple[int, float]]:
        if not documents:
            return []
        base_url = (credentials.get("base_url") or self._default_base_url).rstrip("/")
        url = f"{base_url}{self._rerank_path}"
        headers = {"Content-Type": "application/json"}
        api_key = (credentials.get("api_key") or "").strip()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload = {
            "model": model,
            "query": query,
            "documents": list(documents),
            "top_n": min(top_n, len(documents)),
            "return_documents": False,
        }
        try:
            with self._outbound.client() as client:
                response = client.post(url, headers=headers, json=payload, timeout=self._timeout_seconds)
        except (httpx.HTTPError, OSError, OutboundRefusedError) as error:
            raise RerankError(f"Rerank request failed: {error}") from error
        if response.status_code >= 400:
            raise RerankError(f"Rerank provider returned HTTP {response.status_code}.")
        try:
            data = response.json()
        except ValueError as error:
            raise RerankError("Rerank provider returned invalid JSON.") from error
        return _parse_results(data, len(documents))


def _parse_results(data: Any, total_documents: int) -> list[tuple[int, float]]:
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise RerankError("Rerank provider response is missing 'results'.")
    ranked: list[tuple[int, float]] = []
    seen: set[int] = set()
    for item in data["results"]:
        if not isinstance(item, dict):
            continue
        index = item.get("index")
        raw_score = item.get("relevance_score", item.get("score"))
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < total_documents:
            raise RerankError("Rerank provider returned an out-of-range index.")
        if index in seen:
            continue
        if not isinstance(raw_score, (int, float)) or isinstance(raw_score, bool) or not math.isfinite(raw_score):
            raise RerankError("Rerank provider returned an invalid score.")
        seen.add(index)
        ranked.append((index, max(0.0, min(1.0, float(raw_score)))))
    ranked.sort(key=lambda pair: (-pair[1], pair[0]))
    return ranked


def openrouter_rerank_plugin(outbound: OutboundHttp) -> CohereCompatibleRerankPlugin:
    return CohereCompatibleRerankPlugin(
        outbound,
        RerankPluginManifest(
            name="openrouter",
            label="OpenRouter",
            description="Rerank models via OpenRouter (for example cohere/rerank-v3.5).",
            model_placeholder="cohere/rerank-v3.5",
        ),
        default_base_url=OPENROUTER_BASE_URL,
    )


def openai_compatible_rerank_plugin(outbound: OutboundHttp) -> CohereCompatibleRerankPlugin:
    return CohereCompatibleRerankPlugin(
        outbound,
        RerankPluginManifest(
            name="openai",
            label="OpenAI-compatible",
            description=(
                "Cohere-compatible /rerank endpoint using the OpenAI provider base URL (Jina, Cohere, TEI, vLLM)."
            ),
            model_placeholder="BAAI/bge-reranker-v2-m3",
            requires_custom_base_url=True,
        ),
        default_base_url=OPENAI_DEFAULT_BASE_URL,
    )
