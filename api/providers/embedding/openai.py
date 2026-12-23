"""OpenAI embeddings, or any OpenAI-compatible endpoint when the provider's base URL is set.

Batch limits stay well under OpenAI's caps (2,048 inputs and 300,000 tokens per request,
8,192 tokens per input): 256 inputs and 100,000 characters. Our own choice, not a provider rule.
"""

from collections.abc import Mapping
from typing import override

import httpx
from pydantic_ai.embeddings import EmbeddingModel
from pydantic_ai.embeddings.openai import OpenAIEmbeddingModel
from pydantic_ai.providers.openai import OpenAIProvider

from providers.embedding.base import PydanticAIEmbeddingPlugin
from services.embeddings.contracts import EmbeddingPluginManifest

MANIFEST = EmbeddingPluginManifest(
    name="openai",
    label="OpenAI",
    max_batch_inputs=256,
    max_batch_chars=100_000,
    suggested_models=("text-embedding-3-small", "text-embedding-3-large"),
)


class OpenAIEmbeddingPlugin(PydanticAIEmbeddingPlugin):
    @property
    @override
    def manifest(self) -> EmbeddingPluginManifest:
        return MANIFEST

    @override
    def build_model(self, credentials: Mapping[str, str], model: str, http_client: httpx.AsyncClient) -> EmbeddingModel:
        provider = OpenAIProvider(
            api_key=credentials["api_key"], base_url=credentials.get("base_url") or None, http_client=http_client
        )
        return OpenAIEmbeddingModel(model, provider=provider)
