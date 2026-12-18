"""Embedding plugins on Pydantic AI's OpenAI-compatible embedding model.

The plugin is synchronous for its callers (Celery tasks, admin handlers); each call runs one
request in its own event loop with a fresh guarded HTTP client, closed afterwards. Provider
failures become `EmbeddingError` with the same categories as model plugins.
"""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence

import httpx
from pydantic_ai.embeddings import EmbeddingModel
from pydantic_ai.exceptions import AgentRunError, ModelAPIError

from enums.providers import EmbeddingPurpose
from libs.outbound_http import OutboundHttp, OutboundRefusedError
from providers.model.base import classify_model_error, error_message
from services.embeddings.contracts import EmbeddingError, EmbeddingPluginManifest, RawEmbeddings

TIMEOUT_SECONDS = 60.0


class PydanticAIEmbeddingPlugin(ABC):
    def __init__(self, outbound: OutboundHttp) -> None:
        self._outbound = outbound

    @property
    @abstractmethod
    def manifest(self) -> EmbeddingPluginManifest: ...

    @abstractmethod
    def build_model(self, credentials: Mapping[str, str], model: str, http_client: httpx.AsyncClient) -> EmbeddingModel:
        """A Pydantic AI embedding model sending through `http_client`. Must not make network calls."""

    def embed(
        self, credentials: Mapping[str, str], model: str, texts: Sequence[str], purpose: EmbeddingPurpose
    ) -> RawEmbeddings:
        try:
            return asyncio.run(asyncio.wait_for(self._embed(credentials, model, texts, purpose), TIMEOUT_SECONDS))
        except (ModelAPIError, AgentRunError, TimeoutError, OSError, OutboundRefusedError) as error:
            kind = classify_model_error(error)
            retry_after = error.retry_after if isinstance(error, ModelAPIError) else None
            raise EmbeddingError(kind, error_message(kind), retry_after=retry_after) from error

    async def _embed(
        self, credentials: Mapping[str, str], model: str, texts: Sequence[str], purpose: EmbeddingPurpose
    ) -> RawEmbeddings:
        async with self._outbound.async_client() as http_client:
            embedding_model = self.build_model(credentials, model, http_client)
            result = await embedding_model.embed(list(texts), input_type=purpose.value)
        return RawEmbeddings(
            vectors=[list(v) for v in result.embeddings],
            input_tokens=result.usage.input_tokens or 0,
        )
