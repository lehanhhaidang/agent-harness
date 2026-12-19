"""Which knowledge bases an app retrieves from, and how it merges their results.

Every admin (owner or admin) may change it. Read access is not decided here: an end user
still finds only chunks their roles may read (see `services.retrieval`).
"""

from dataclasses import dataclass

from enums.providers import EmbeddingAvailability
from libs.caller import AdminCaller, AppId
from services.knowledge.contracts import (
    AppKnowledge,
    AppKnowledgeStore,
    EmbeddingProviders,
    InvalidKnowledgeSettingsError,
)
from services.knowledge.validation import check_app_retrieval

MAX_KNOWLEDGE_BASES_PER_APP = 50


@dataclass(frozen=True, slots=True)
class AppKnowledgeService:
    store: AppKnowledgeStore
    max_per_app: int = MAX_KNOWLEDGE_BASES_PER_APP
    rerankers: EmbeddingProviders | None = None

    def get(self, caller: AdminCaller, app_id: AppId) -> AppKnowledge:
        """Raises `AppNotFoundError`."""
        return self.store.get_app_knowledge(caller.workspace_id, app_id)

    def set(self, caller: AdminCaller, app_id: AppId, knowledge: AppKnowledge) -> AppKnowledge:
        """Raises `AppNotFoundError`, `KnowledgeBaseNotFoundError`, or `InvalidKnowledgeSettingsError`."""
        ids = tuple(dict.fromkeys(knowledge.knowledge_base_ids))
        if len(ids) > self.max_per_app:
            raise InvalidKnowledgeSettingsError(f"An app can use at most {self.max_per_app} knowledge bases.")
        retrieval = check_app_retrieval(knowledge.retrieval)
        if retrieval.rerank_enabled and retrieval.rerank_provider and self.rerankers is not None:
            avail = self.rerankers.availability(caller.workspace_id, retrieval.rerank_provider)
            if avail is EmbeddingAvailability.UNSUPPORTED:
                raise InvalidKnowledgeSettingsError(f"{retrieval.rerank_provider} does not support reranking.")
            if avail is EmbeddingAvailability.NOT_CONFIGURED:
                raise InvalidKnowledgeSettingsError(
                    f"Save the {retrieval.rerank_provider} credentials before using it for reranking."
                )
        checked = AppKnowledge(knowledge_base_ids=ids, retrieval=retrieval)
        return self.store.set_app_knowledge(caller.workspace_id, app_id, checked)
