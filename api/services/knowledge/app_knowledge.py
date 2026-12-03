"""Which knowledge bases an app retrieves from, and how it merges their results.

Every admin (owner or admin) may change it. Read access is not decided here: an end user
still finds only chunks their roles may read (see `services.retrieval`).
"""

from dataclasses import dataclass

from libs.caller import AdminCaller, AppId
from services.knowledge.contracts import AppKnowledge, AppKnowledgeStore, InvalidKnowledgeSettingsError
from services.knowledge.validation import check_app_retrieval

MAX_KNOWLEDGE_BASES_PER_APP = 50


@dataclass(frozen=True, slots=True)
class AppKnowledgeService:
    store: AppKnowledgeStore

    def get(self, caller: AdminCaller, app_id: AppId) -> AppKnowledge:
        """Raises `AppNotFoundError`."""
        return self.store.get_app_knowledge(caller.workspace_id, app_id)

    def set(self, caller: AdminCaller, app_id: AppId, knowledge: AppKnowledge) -> AppKnowledge:
        """Raises `AppNotFoundError`, `KnowledgeBaseNotFoundError`, or `InvalidKnowledgeSettingsError`."""
        ids = tuple(dict.fromkeys(knowledge.knowledge_base_ids))
        if len(ids) > MAX_KNOWLEDGE_BASES_PER_APP:
            raise InvalidKnowledgeSettingsError(
                f"An app can use at most {MAX_KNOWLEDGE_BASES_PER_APP} knowledge bases."
            )
        checked = AppKnowledge(knowledge_base_ids=ids, retrieval=check_app_retrieval(knowledge.retrieval))
        return self.store.set_app_knowledge(caller.workspace_id, app_id, checked)
