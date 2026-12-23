"""Which knowledge bases an app retrieves from, and how it merges their results.

Every admin (owner or admin) may change it. Read access is not decided here: an end user
still finds only chunks their roles may read (see `services.retrieval`).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from domain.knowledge.properties import InvalidPropertyError, PropertyCondition, check_conditions
from enums.providers import EmbeddingAvailability
from libs.caller import AdminCaller, AppId
from services.knowledge.contracts import (
    AppKnowledge,
    AppKnowledgeStore,
    EmbeddingProviders,
    InvalidKnowledgeSettingsError,
    KnowledgeBaseId,
    KnowledgeBaseSource,
)
from services.knowledge.validation import check_app_retrieval

MAX_KNOWLEDGE_BASES_PER_APP = 50


@dataclass(frozen=True, slots=True)
class AppKnowledgeService:
    store: AppKnowledgeStore
    knowledge_bases: KnowledgeBaseSource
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
            avail = self.rerankers.availability(caller.workspace_id, retrieval.rerank_provider, retrieval.rerank_model)
            if avail is EmbeddingAvailability.UNSUPPORTED:
                raise InvalidKnowledgeSettingsError(f"{retrieval.rerank_provider} does not support reranking.")
            if avail is EmbeddingAvailability.NOT_CONFIGURED:
                raise InvalidKnowledgeSettingsError(
                    f"Save the {retrieval.rerank_provider} credentials before using it for reranking."
                )
        checked = AppKnowledge(
            knowledge_base_ids=ids,
            retrieval=retrieval,
            filters=self._checked_filters(caller, ids, knowledge.filters),
        )
        return self.store.set_app_knowledge(caller.workspace_id, app_id, checked)

    def _checked_filters(
        self,
        caller: AdminCaller,
        linked: Sequence[KnowledgeBaseId],
        filters: Mapping[KnowledgeBaseId, tuple[PropertyCondition, ...]],
    ) -> dict[KnowledgeBaseId, tuple[PropertyCondition, ...]]:
        """Conditions are refused on a base the app does not use, and on fields the base does not have; an
        external base has none."""
        checked = {}
        for kb_id, conditions in filters.items():
            if not conditions:
                continue
            if kb_id not in linked:
                raise InvalidKnowledgeSettingsError("Conditions can only be set on the app's own knowledge bases.")
            kb = self.knowledge_bases.get_knowledge_base(caller.workspace_id, kb_id)
            if kb.settings.external is not None:
                raise InvalidKnowledgeSettingsError(
                    f"{kb.settings.name} is an external knowledge base: its documents have no properties to filter by."
                )
            try:
                checked[kb_id] = check_conditions(kb.property_fields, conditions)
            except InvalidPropertyError as error:
                raise InvalidKnowledgeSettingsError(f"{kb.settings.name}: {error.message}") from error
        return checked
