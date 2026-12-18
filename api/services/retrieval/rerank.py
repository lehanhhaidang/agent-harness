"""Reranking retrieved chunks via a workspace's configured rerank provider plugin."""

from dataclasses import dataclass, replace

from enums.providers import EmbeddingAvailability
from libs.caller import AdminCaller, WorkspaceId
from services.retrieval.contracts import (
    RerankCredentials,
    RerankError,
    RerankPluginCatalog,
    RerankProviderSummary,
    RerankRequest,
    RetrievedChunk,
)


@dataclass(frozen=True, slots=True)
class RerankService:
    plugins: RerankPluginCatalog
    credentials: RerankCredentials

    def list_providers(self, caller: AdminCaller) -> list[RerankProviderSummary]:
        configured = self.credentials.configured(caller.workspace_id)
        return [
            RerankProviderSummary(
                name=plugin.manifest.name,
                label=plugin.manifest.label,
                configured=plugin.manifest.name in configured,
                model_placeholder=plugin.manifest.model_placeholder,
            )
            for plugin in self.plugins.all()
        ]

    def availability(self, workspace_id: WorkspaceId, provider: str) -> EmbeddingAvailability:
        if self.plugins.find(provider) is None:
            return EmbeddingAvailability.UNSUPPORTED
        if provider not in self.credentials.configured(workspace_id):
            return EmbeddingAvailability.NOT_CONFIGURED
        return EmbeddingAvailability.READY

    def rerank(self, request: RerankRequest) -> list[RetrievedChunk]:
        if not request.chunks or request.top_n <= 0:
            return []
        plugin = self.plugins.find(request.provider)
        if plugin is None:
            raise RerankError(f"Unknown rerank provider: {request.provider}.")
        creds = self.credentials.get(request.workspace_id, request.provider)
        if creds is None:
            raise RerankError(f"Credentials are not configured for rerank provider: {request.provider}.")
        ranked = plugin.rerank(
            creds, request.model, request.query, [chunk.content for chunk in request.chunks], request.top_n
        )
        return [replace(request.chunks[index], score=score) for index, score in ranked[: request.top_n]]
