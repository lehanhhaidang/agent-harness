"""An app's conditions on document properties, checked against the fields of its knowledge bases."""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from uuid import UUID

import pytest

from domain.knowledge.properties import PropertyCondition, PropertyField
from enums.accounts import WorkspaceRole
from enums.knowledge import PropertyOperator, PropertyType
from libs.caller import AccountId, AdminCaller, AppId, WorkspaceId
from services.external_knowledge.contracts import ExternalApiId
from services.knowledge.app_knowledge import AppKnowledgeService
from services.knowledge.contracts import (
    AppKnowledge,
    ExternalSource,
    InvalidKnowledgeSettingsError,
    KnowledgeBaseId,
    KnowledgeBaseRecord,
    KnowledgeBaseSettings,
)

CALLER = AdminCaller(account_id=AccountId(UUID(int=9)), workspace_id=WorkspaceId(UUID(int=1)), role=WorkspaceRole.ADMIN)
APP, KB, EXTERNAL = AppId(UUID(int=2)), KnowledgeBaseId(UUID(int=3)), KnowledgeBaseId(UUID(int=4))
ACTIVE = PropertyCondition("status", PropertyOperator.IS, " active ")


@dataclass
class Store:
    saved: list[AppKnowledge] = field(default_factory=list)

    def get_app_knowledge(self, workspace_id: WorkspaceId, app_id: AppId) -> AppKnowledge:
        return self.saved[-1]

    def set_app_knowledge(self, workspace_id: WorkspaceId, app_id: AppId, knowledge: AppKnowledge) -> AppKnowledge:
        self.saved.append(knowledge)
        return knowledge

    def get_knowledge_base(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> KnowledgeBaseRecord:
        external = ExternalSource(ExternalApiId(UUID(int=5)), "x") if kb_id == EXTERNAL else None
        fields = () if external else (PropertyField("status", PropertyType.TEXT),)
        settings = KnowledgeBaseSettings(name="Policies", external=external)
        return KnowledgeBaseRecord(kb_id, settings, None, 0, datetime(2026, 12, 23, tzinfo=UTC), fields)


def test_conditions_are_saved_normalized() -> None:
    store = Store()

    saved = AppKnowledgeService(store, store).set(CALLER, APP, AppKnowledge((KB,), filters={KB: (ACTIVE,)}))

    assert saved.filters == {KB: (replace(ACTIVE, value="active"),)}


@pytest.mark.parametrize(
    ("linked", "conditions"),
    [
        ((KB, EXTERNAL), {EXTERNAL: (ACTIVE,)}),
        ((EXTERNAL,), {KB: (ACTIVE,)}),
        ((KB,), {KB: (replace(ACTIVE, field="team"),)}),
    ],
    ids=["external base", "base not linked", "unknown field"],
)
def test_conditions_that_cannot_apply_are_refused(
    linked: tuple[KnowledgeBaseId, ...], conditions: dict[KnowledgeBaseId, tuple[PropertyCondition, ...]]
) -> None:
    store = Store()

    with pytest.raises(InvalidKnowledgeSettingsError):
        AppKnowledgeService(store, store).set(CALLER, APP, AppKnowledge(linked, filters=conditions))

    assert store.saved == []
