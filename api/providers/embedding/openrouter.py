"""OpenRouter embeddings (`/api/v1/embeddings`, OpenAI-compatible), on the OpenRouter key saved for chat.

Same batch limits as the OpenAI plugin; OpenRouter forwards to the model's vendor.
"""

from collections.abc import Mapping
from typing import override

import httpx
from pydantic_ai.embeddings import EmbeddingModel
from pydantic_ai.embeddings.openai import OpenAIEmbeddingModel
from pydantic_ai.providers.openrouter import OpenRouterProvider

from providers.embedding.base import PydanticAIEmbeddingPlugin
from services.embeddings.contracts import EmbeddingPluginManifest

MANIFEST = EmbeddingPluginManifest(
    name="openrouter",
    label="OpenRouter",
    max_batch_inputs=256,
    max_batch_chars=100_000,
    suggested_models=("openai/text-embedding-3-small", "openai/text-embedding-3-large", "baai/bge-m3"),
)


class OpenRouterEmbeddingPlugin(PydanticAIEmbeddingPlugin):
    @property
    @override
    def manifest(self) -> EmbeddingPluginManifest:
        return MANIFEST

    @override
    def build_model(self, credentials: Mapping[str, str], model: str, http_client: httpx.AsyncClient) -> EmbeddingModel:
        provider = OpenRouterProvider(api_key=credentials["api_key"], http_client=http_client)
        return OpenAIEmbeddingModel(model, provider=provider)
