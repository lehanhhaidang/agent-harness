"""Filtering by document properties on PostgreSQL: the examples of spec P1-later-05, section 4.5, and field changes."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session, sessionmaker

from domain.knowledge.properties import PropertyCondition, PropertyField, PropertyValue
from enums.knowledge import PropertyOperator, PropertyType
from libs.caller import AppId, WorkspaceId
from models import App
from repositories.knowledge.app_knowledge_repository import SqlAppKnowledgeStore
from repositories.retrieval.search_repository import SqlSearchIndex
from services.ingestion.indexing import IndexOutcome
from services.knowledge.contracts import (
    AppKnowledge,
    AppRetrievalSettings,
    DocumentId,
    DocumentNotFoundError,
    EmbeddingChoice,
    KnowledgeBaseId,
    KnowledgeBaseNotFoundError,
    PropertyChange,
    PropertyFieldHasValuesError,
    PropertyFieldInUseError,
    PropertyFieldsChangedError,
)
from services.retrieval.contracts import DocumentContextRequest, Requester, SearchScope
from services.retrieval.service import RetrievalService
from tests.integration.knowledge_world import World, build_world
from tests.integration.retrieval.test_retrieval import NoExternal

NOW = datetime(2026, 12, 23, 9, tzinfo=UTC)
TODAY = NOW.date()
STATUS = PropertyField("status", PropertyType.TEXT)
DEPARTMENT = PropertyField("department", PropertyType.TEXT)
UNTIL = PropertyField("effective_to", PropertyType.DATE)
PRICE = PropertyField("price", PropertyType.NUMBER)
FIELDS = (STATUS, DEPARTMENT, UNTIL, PRICE)
Op = PropertyOperator
ACTIVE = PropertyCondition("status", Op.IS, "active")
QUESTION = "annual leave days"
OLD = "Annual leave days: annual leave is twelve days. Leave days are annual."
NEW = "Staff may take fifteen days of leave."


@pytest.fixture
def world(session_factory: sessionmaker[Session], tmp_path: Path) -> World:
    return build_world(session_factory, tmp_path)


@pytest.fixture
def retrieval(world: World) -> RetrievalService:
    return RetrievalService(
        knowledge_bases=world.knowledge,
        apps=SqlAppKnowledgeStore(world.sessions),
        index=SqlSearchIndex(world.sessions),
        embedder=world.embedder,
        external=NoExternal(),
        clock=lambda: NOW,
    )


def make_base(world: World, embedding: EmbeddingChoice | None = None) -> KnowledgeBaseId:
    kb = world.knowledge_base(embedding=embedding)
    world.knowledge.set_property_fields(world.workspace_id, kb, FIELDS)
    return kb


def put(world: World, kb: KnowledgeBaseId, values: dict[str, PropertyValue | None], *ids: DocumentId) -> None:
    change = PropertyChange(world.workspace_id, kb, ids, FIELDS, values)
    world.knowledge.change_document_properties(change)


def add(world: World, kb: KnowledgeBaseId, name: str, content: str, **values: PropertyValue) -> DocumentId:
    doc = world.upload(kb, name, content.encode())
    assert world.index(kb, doc) is IndexOutcome.INDEXED
    if values:
        put(world, kb, dict(values), doc)
    return doc


def make_app(world: World, kb: KnowledgeBaseId, *conditions: PropertyCondition, name: str = "Helper") -> AppId:
    with world.sessions.begin() as session:
        app = App(workspace_id=world.workspace_id, name=name)
        session.add(app)
        session.flush()
        app_id = AppId(app.id)
    filters = {kb: conditions} if conditions else {}
    settings = AppRetrievalSettings(top_k=10)
    SqlAppKnowledgeStore(world.sessions).set_app_knowledge(
        world.workspace_id, app_id, AppKnowledge((kb,), settings, filters)
    )
    return app_id


@pytest.mark.parametrize("embedding", [EmbeddingChoice(), None], ids=["keywords", "vectors"])
def test_only_the_active_policy_is_found_even_when_the_expired_one_matches_better(
    world: World, retrieval: RetrievalService, embedding: EmbeddingChoice | None
) -> None:
    kb = make_base(world, embedding)
    expired = add(world, kb, "policy_2024.txt", OLD, status="expired")
    add(world, kb, "policy_2026.txt", NEW, status="active")

    def found(app_id: AppId) -> list[str]:
        result = retrieval.retrieve_for_app(world.workspace_id, app_id, Requester(), QUESTION)
        return [c.document_name for c in result.chunks]

    filtered = make_app(world, kb, ACTIVE, name="Filtered")
    unfiltered = make_app(world, kb, name="Unfiltered")

    assert found(filtered) == ["policy_2026.txt"]
    assert set(found(unfiltered)) == {"policy_2024.txt", "policy_2026.txt"}
    if embedding is not None:
        assert found(unfiltered)[0] == "policy_2024.txt"

    def read(app_id: AppId) -> int:
        request = DocumentContextRequest(world.workspace_id, app_id, Requester(), expired, 1)
        return len(retrieval.read_document_context(request))

    assert (read(filtered), read(unfiltered)) == (0, 1)


def test_an_end_date_keeps_open_ended_documents_and_drops_ended_ones(world: World, retrieval: RetrievalService) -> None:
    kb = make_base(world)
    add(world, kb, "open.txt", NEW)
    for name, until in {"yesterday": -1, "today": 0, "next_year": 365}.items():
        add(world, kb, f"{name}.txt", f"{NEW} {name}", effective_to=(TODAY + timedelta(days=until)).isoformat())
    app_id = make_app(world, kb, PropertyCondition("effective_to", Op.GTE, "today", or_empty=True))

    result = retrieval.retrieve_for_app(world.workspace_id, app_id, Requester(), "days of leave")

    assert {c.document_name for c in result.chunks} == {"open.txt", "today.txt", "next_year.txt"}


def test_the_agents_filters_narrow_the_admins_and_never_loosen_them(world: World, retrieval: RetrievalService) -> None:
    kb = make_base(world)
    add(world, kb, "hr.txt", NEW, status="active", department="HR")
    add(world, kb, "it.txt", f"{NEW} IT", status="active", department="IT")
    add(world, kb, "old.txt", OLD, status="expired", department="HR")
    app_id = make_app(world, kb, ACTIVE)

    def found(*filters: PropertyCondition) -> list[str]:
        result = retrieval.retrieve_for_app(world.workspace_id, app_id, Requester(), "leave", filters)
        return [c.document_name for c in result.chunks]

    assert found(PropertyCondition("department", Op.IS, "HR")) == ["hr.txt"]
    assert found(replace(ACTIVE, value="expired")) == []
    assert found(replace(ACTIVE, value="expired", or_empty=True)) == []
    [listed] = retrieval.readable_knowledge_bases(world.workspace_id, app_id, Requester())
    assert {f.field.name: f.values for f in listed.fields} == {
        "status": ("active",),
        "department": ("HR", "IT"),
        "effective_to": (),
        "price": (),
    }


def test_each_operator_on_stored_values(world: World) -> None:
    kb = make_base(world, EmbeddingChoice())
    add(world, kb, "a.txt", NEW, status="a'); --", price=9, effective_to="2026-01-31")
    add(world, kb, "b.txt", f"{NEW} b", status="b", price=10.5, effective_to="2026-02-01")
    add(world, kb, "none.txt", f"{NEW} none")
    index = SqlSearchIndex(world.sessions)

    def found(field: str, operator: Op, value: str | float | tuple[str, ...] | None = None, **more: bool) -> str:
        scope = SearchScope(world.workspace_id, kb, (PropertyCondition(field, operator, value, **more),))
        hits = index.keyword_search(scope, ["leave"], None, 10)
        return " ".join(sorted(h.document_name.removesuffix(".txt") for h in hits))

    assert found("status", Op.IS, "a'); --") == "a"
    assert found("status", Op.IS_NOT, "b") == "a"
    assert found("status", Op.IS_NOT, "b", or_empty=True) == "a none"
    assert found("status", Op.IN, ("b", "c")) == "b"
    assert found("status", Op.EMPTY) == "none"
    assert found("status", Op.NOT_EMPTY) == "a b"
    assert found("price", Op.IS, 9.0) == "a"
    assert found("price", Op.GT, 9) == "b"  # as numbers: as text, "10.5" sorts before "9"
    assert found("price", Op.LTE, 10.5) == "a b"
    assert found("effective_to", Op.LT, date(2026, 2, 1).isoformat()) == "a"
    assert found("effective_to", Op.GTE, "2026-02-01") == "b"
    assert found("status", Op.IS, 5) == ""  # another type than stored never fails the search
    assert found("x' OR TRUE --", Op.IS, "a") == ""


def test_changing_properties_touches_all_named_documents_or_none_and_indexes_nothing(world: World) -> None:
    kb = make_base(world)
    first, second = add(world, kb, "a.txt", NEW, status="active"), add(world, kb, "b.txt", f"{NEW} b", price=5)
    calls = len(world.embedder.calls)

    put(world, kb, {"status": None, "department": "HR"}, first, second)

    documents = world.knowledge.list_documents(world.workspace_id, kb)
    assert [dict(d.properties) for d in documents] == [{"department": "HR"}, {"price": 5, "department": "HR"}]
    with pytest.raises(DocumentNotFoundError):
        put(world, kb, {"department": "IT"}, first, DocumentId(uuid4()))
    assert world.document(first).properties == {"department": "HR"}
    assert world.index(kb, first) is IndexOutcome.UNCHANGED
    assert len(world.embedder.calls) == calls

    with pytest.raises(KnowledgeBaseNotFoundError):
        world.knowledge.change_document_properties(
            PropertyChange(WorkspaceId(uuid4()), kb, (first,), FIELDS, {"department": "IT"})
        )


def test_a_field_agents_filter_on_stays_and_another_loses_its_values(world: World) -> None:
    kb = make_base(world)
    doc = add(world, kb, "a.txt", NEW, status="active", department="HR")
    for name in ("Zoe", "Ann"):
        make_app(world, kb, ACTIVE, name=name)

    def set_fields(*fields: PropertyField) -> None:
        world.knowledge.set_property_fields(world.workspace_id, kb, fields)

    with pytest.raises(PropertyFieldInUseError) as refused:
        set_fields(DEPARTMENT)
    assert (refused.value.field_name, refused.value.used_by) == ("status", ("Ann", "Zoe"))
    with pytest.raises(PropertyFieldHasValuesError):
        set_fields(STATUS, PropertyField("department", PropertyType.NUMBER))
    assert world.document(doc).properties == {"status": "active", "department": "HR"}

    set_fields(PropertyField("price", PropertyType.DATE), STATUS)

    assert world.document(doc).properties == {"status": "active"}
    with pytest.raises(PropertyFieldsChangedError):
        put(world, kb, {"department": "IT"}, doc)
    with pytest.raises(PropertyFieldsChangedError):
        make_app(world, kb, PropertyCondition("department", Op.IS, "HR"), name="Late")
