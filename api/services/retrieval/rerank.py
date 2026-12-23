"""Reranking retrieved chunks via a workspace's configured rerank provider plugin."""

from dataclasses import dataclass, replace
from urllib.parse import urlparse

from domain.ingestion.headings import with_heading
from enums.providers import EmbeddingAvailability, ManagedModelKind
from libs.caller import AdminCaller, WorkspaceId
from services.managed_models.contracts import ManagedModelNames, require_lent
from services.providers.contracts import MANAGED_PROVIDER
from services.retrieval.contracts import (
    RerankCredentials,
    RerankError,
    RerankPlugin,
    RerankPluginCatalog,
    RerankProviderSummary,
    RerankRequest,
    RetrievedChunk,
)

STOCK_OPENAI_HOSTS = frozenset({"api.openai.com"})
"""Upstream hosts known not to expose a `/rerank` endpoint."""


@dataclass(frozen=True, slots=True)
class RerankService:
    plugins: RerankPluginCatalog
    credentials: RerankCredentials
    managed: ManagedModelNames | None = None

    def list_providers(self, caller: AdminCaller) -> list[RerankProviderSummary]:
        configured = self.credentials.configured(caller.workspace_id)
        lent = self._lent(caller.workspace_id)
        return [
            RerankProviderSummary(
                name=plugin.manifest.name,
                label=plugin.manifest.label,
                configured=plugin.manifest.name == MANAGED_PROVIDER
                or self._is_configured(caller.workspace_id, plugin, configured),
                model_placeholder=lent[0]
                if plugin.manifest.name == MANAGED_PROVIDER
                else plugin.manifest.model_placeholder,
                models=lent if plugin.manifest.name == MANAGED_PROVIDER else (),
            )
            for plugin in self.plugins.all()
            if lent or plugin.manifest.name != MANAGED_PROVIDER
        ]

    def _lent(self, workspace_id: WorkspaceId) -> tuple[str, ...]:
        return self.managed.names(workspace_id, ManagedModelKind.RERANK) if self.managed else ()

    def availability(self, workspace_id: WorkspaceId, provider: str, model: str | None = None) -> EmbeddingAvailability:
        """Raises `ModelNotAvailableError` for a `model` the managed provider does not lend."""
        if provider == MANAGED_PROVIDER:
            require_lent(self.managed, workspace_id, ManagedModelKind.RERANK, (provider, model))
            return EmbeddingAvailability.READY
        plugin = self.plugins.find(provider)
        if plugin is None:
            return EmbeddingAvailability.UNSUPPORTED
        if not self._is_configured(workspace_id, plugin, self.credentials.configured(workspace_id)):
            return EmbeddingAvailability.NOT_CONFIGURED
        return EmbeddingAvailability.READY

    def _is_configured(self, workspace_id: WorkspaceId, plugin: RerankPlugin, configured: set[str]) -> bool:
        if plugin.manifest.name not in configured:
            return False
        if not plugin.manifest.requires_custom_base_url:
            return True
        creds = self.credentials.get(workspace_id, plugin.manifest.name) or {}
        base_url = creds.get("base_url", "").strip()
        if not base_url:
            return False
        return (urlparse(base_url).hostname or "").lower() not in STOCK_OPENAI_HOSTS

    def rerank(self, request: RerankRequest) -> list[RetrievedChunk]:
        if not request.chunks or request.top_n <= 0:
            return []
        plugin = self.plugins.find(request.provider)
        if plugin is None:
            raise RerankError(f"Unknown rerank provider: {request.provider}.")
        creds = self.credentials.get(request.workspace_id, request.provider)
        if creds is None:
            raise RerankError(f"Credentials are not configured for rerank provider: {request.provider}.")
        texts = [with_heading(chunk.heading, chunk.content) for chunk in request.chunks]
        ranked = plugin.rerank(creds, request.model, request.query, texts, request.top_n)
        return [replace(request.chunks[index], score=score) for index, score in ranked[: request.top_n]]
