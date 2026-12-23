"""The "Agent Harness" provider: models the system admin lends to a workspace.

It is an ordinary plugin of each registry, so every slice that calls a model goes through it without knowing it.
Its credentials name the workspace instead of holding a key. At each call the alias is looked up, the month's
tokens are checked, the real plugin does the work, and the tokens are recorded. What a provider answers with an
error is reduced to its category: the text could name the real model, its address, or part of the key.
"""

from collections.abc import AsyncGenerator, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Any, override
from uuid import UUID

import httpx
from pydantic_ai import RunContext
from pydantic_ai.exceptions import ModelAPIError, ModelContextWindowExceededError, ModelHTTPError
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import Model, ModelRequestParameters, StreamedResponse
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import ModelSettings

from enums.providers import EmbeddingPurpose, ManagedModelKind, ProviderErrorKind
from libs.caller import WorkspaceId
from libs.outbound_http import OutboundHttp
from providers.model.base import PydanticAIModelPlugin, classify_model_error, error_message
from services.embeddings.contracts import (
    EmbeddingError,
    EmbeddingPluginCatalog,
    EmbeddingPluginManifest,
    RawEmbeddings,
)
from services.managed_models.contracts import ManagedCall, ManagedModelGate, ManagedModelRefusedError
from services.providers.contracts import (
    MANAGED_PROVIDER,
    MANAGED_PROVIDER_LABEL,
    WORKSPACE_REFERENCE,
    CredentialValues,
    ModelPluginManifest,
    UnknownProviderError,
)
from services.retrieval.contracts import RerankError, RerankPluginCatalog, RerankPluginManifest

DESCRIPTION = "Models provided by whoever runs this server. They need no key."
_STATUS_OF = {
    ProviderErrorKind.AUTH: 401,
    ProviderErrorKind.QUOTA: 402,
    ProviderErrorKind.INVALID_REQUEST: 400,
    ProviderErrorKind.RATE_LIMIT: 429,
}


def _workspace(credentials: Mapping[str, str]) -> WorkspaceId:
    return WorkspaceId(UUID(credentials[WORKSPACE_REFERENCE]))


def _refusal(error: ManagedModelRefusedError, alias: str) -> ModelHTTPError:
    return ModelHTTPError(_STATUS_OF.get(error.kind, 403), alias, error.message)


def _private(error: ModelAPIError, alias: str) -> ModelAPIError:
    """The same category of failure, without what the provider wrote."""
    if isinstance(error, ModelContextWindowExceededError):
        return ModelContextWindowExceededError(alias, error_message(ProviderErrorKind.CONTEXT_TOO_LONG))
    kind = classify_model_error(error)
    retry_after = error.retry_after if isinstance(error, ModelHTTPError) else None
    return ModelHTTPError(_STATUS_OF.get(kind, 503), alias, retry_after=retry_after)


class RefusedModel(Model):
    """Stands for an alias that is not lent: fails when it is called, so callers handle it as a provider error."""

    def __init__(self, alias: str, error: ManagedModelRefusedError) -> None:
        super().__init__()
        self._alias = alias
        self._error = error

    @property
    @override
    def model_name(self) -> str:
        return self._alias

    @property
    @override
    def system(self) -> str:
        return MANAGED_PROVIDER

    @override
    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        raise _refusal(self._error, self._alias)

    @override
    @asynccontextmanager
    async def request_stream(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: RunContext[Any] | None = None,
    ) -> AsyncGenerator[StreamedResponse]:
        raise _refusal(self._error, self._alias)
        yield  # pragma: no cover - makes this a generator


class MeteredModel(WrapperModel):
    """The real model of one alias: each request is checked against the month's tokens and recorded."""

    def __init__(self, wrapped: Model, gate: ManagedModelGate, call: ManagedCall) -> None:
        super().__init__(wrapped)
        self._gate = gate
        self._call = call

    @property
    @override
    def model_name(self) -> str:
        return self._call.alias

    @override
    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        self._require_tokens()
        try:
            response = await super().request(messages, model_settings, model_request_parameters)
        except ModelAPIError as error:
            raise _private(error, self._call.alias) from error
        self._gate.record(self._call, response.usage.input_tokens, response.usage.output_tokens)
        return response

    @override
    @asynccontextmanager
    async def request_stream(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: RunContext[Any] | None = None,
    ) -> AsyncGenerator[StreamedResponse]:
        self._require_tokens()
        try:
            async with super().request_stream(
                messages, model_settings, model_request_parameters, run_context
            ) as stream:
                try:
                    yield stream
                finally:
                    # Also when the reader stopped early: the tokens so far were spent.
                    self._gate.record(self._call, stream.usage.input_tokens, stream.usage.output_tokens)
        except ModelAPIError as error:
            raise _private(error, self._call.alias) from error

    def _require_tokens(self) -> None:
        try:
            self._gate.require_tokens(self._call.workspace_id)
        except ManagedModelRefusedError as error:
            raise _refusal(error, self._call.alias) from error


class ManagedModelPlugin(PydanticAIModelPlugin):
    def __init__(self, outbound: OutboundHttp, models: Mapping[str, PydanticAIModelPlugin], gate: ManagedModelGate):
        super().__init__(outbound)
        self._models = models
        self._gate = gate

    @property
    @override
    def manifest(self) -> ModelPluginManifest:
        return ModelPluginManifest(
            name=MANAGED_PROVIDER, label=MANAGED_PROVIDER_LABEL, description=DESCRIPTION, credential_schema=()
        )

    @override
    def build_model(self, credentials: CredentialValues, model: str, http_client: httpx.AsyncClient) -> Model:
        try:
            call = self._gate.open(_workspace(credentials), ManagedModelKind.CHAT, model)
        except ManagedModelRefusedError as error:
            return RefusedModel(model, error)
        plugin = self._models.get(call.provider)
        if plugin is None:
            raise UnknownProviderError
        return MeteredModel(plugin.build_model(call.credentials, call.model, http_client), self._gate, call)

    @override
    def context_window(self, model: str) -> int | None:
        """An alias says nothing about its model; `ContextWindowService` asks the real plugin."""
        return None


class ManagedEmbeddingPlugin:
    def __init__(self, embedders: EmbeddingPluginCatalog, gate: ManagedModelGate) -> None:
        self._embedders = embedders
        self._gate = gate
        limits = [plugin.manifest for plugin in embedders.all()]
        self._manifest = EmbeddingPluginManifest(
            name=MANAGED_PROVIDER,
            label=MANAGED_PROVIDER_LABEL,
            max_batch_inputs=min((m.max_batch_inputs for m in limits), default=1),
            max_batch_chars=min((m.max_batch_chars for m in limits), default=1),
        )

    @property
    def manifest(self) -> EmbeddingPluginManifest:
        """The smallest limits of all: the batch is cut before the alias is looked up."""
        return self._manifest

    def embed(
        self, credentials: Mapping[str, str], model: str, texts: Sequence[str], purpose: EmbeddingPurpose
    ) -> RawEmbeddings:
        try:
            call = self._gate.open(_workspace(credentials), ManagedModelKind.EMBEDDING, model)
            self._gate.require_tokens(call.workspace_id)
        except ManagedModelRefusedError as error:
            raise EmbeddingError(error.kind, error.message) from error
        plugin = self._embedders.find(call.provider)
        if plugin is None:
            raise EmbeddingError(ProviderErrorKind.INVALID_REQUEST, "This model cannot create embeddings.")
        raw = plugin.embed(call.credentials, call.model, texts, purpose)
        self._gate.record(call, raw.input_tokens, 0)
        return raw


class ManagedRerankPlugin:
    """Rerank models report no tokens, so they are limited by the month's tokens but add none."""

    manifest = RerankPluginManifest(
        name=MANAGED_PROVIDER, label=MANAGED_PROVIDER_LABEL, description=DESCRIPTION, model_placeholder=""
    )

    def __init__(self, rerankers: RerankPluginCatalog, gate: ManagedModelGate) -> None:
        self._rerankers = rerankers
        self._gate = gate

    def rerank(
        self, credentials: Mapping[str, str], model: str, query: str, documents: Sequence[str], top_n: int
    ) -> list[tuple[int, float]]:
        try:
            call = self._gate.open(_workspace(credentials), ManagedModelKind.RERANK, model)
            self._gate.require_tokens(call.workspace_id)
        except ManagedModelRefusedError as error:
            raise RerankError(error.message) from error
        plugin = self._rerankers.find(call.provider)
        if plugin is None:
            raise RerankError("This model cannot rerank.")
        try:
            return plugin.rerank(call.credentials, call.model, query, documents, top_n)
        except RerankError as error:
            raise RerankError("The rerank model could not answer.") from error
