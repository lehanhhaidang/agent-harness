"""Retrieval on PostgreSQL with pgvector: access by role inside the query, enabled flags, parents."""

from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from enums.knowledge import RetrievalMethod
from libs.caller import RoleId, WorkspaceId
from models import App, AppRole, KnowledgeBase, Segment
from repositories.knowledge.app_knowledge_repository import SqlAppKnowledgeStore
from repositories.retrieval.search_repository import SqlSearchIndex
from services.external_knowledge.contracts import ExternalQuery, ExternalRecord
from services.knowledge.contracts import (
    DocumentId,
    EmbeddingChoice,
    ExternalSource,
    GeneralChunking,
    KnowledgeBaseId,
    KnowledgeBaseNotFoundError,
    ParentChildChunking,
    RetrievalSettings,
    SegmentId,
)
from services.retrieval.contracts import Requester, RetrievalResult, RetrievalWarning
from services.retrieval.service import RetrievalService
from tests.integration.knowledge_world import World, build_world

LEAVE = "Nhân viên được nghỉ phép mười hai ngày mỗi năm."
SALARY = "Lương được trả vào ngày năm mỗi tháng."
SECRET = "Kế hoạch sáp nhập công ty chỉ dành cho ban giám đốc."


@pytest.fixture
def world(session_factory: sessionmaker[Session], tmp_path: Path) -> World:
    return build_world(session_factory, tmp_path)


class NoExternal:
    """`ExternalSearch` for tests without external bases: any call is a test failure."""

    def search(
        self, workspace_id: WorkspaceId, source: ExternalSource, query: ExternalQuery, requester: Requester
    ) -> list[ExternalRecord]:
        raise AssertionError("no external search expected")


@pytest.fixture
def retrieval(world: World) -> RetrievalService:
    return RetrievalService(
        knowledge_bases=world.knowledge,
        apps=SqlAppKnowledgeStore(world.sessions),
        index=SqlSearchIndex(world.sessions),
        embedder=world.embedder,
        external=NoExternal(),
    )


def make_roles(world: World, *names: str, workspace_id: WorkspaceId | None = None) -> list[RoleId]:
    with world.sessions.begin() as session:
        app = App(
            workspace_id=workspace_id or world.workspace_id,
            name=f"app-{uuid4()}",
            app_code=str(uuid4())[:12],
            site_key=str(uuid4()),
        )
        session.add(app)
        session.flush()
        created = [AppRole(workspace_id=app.workspace_id, app_id=app.id, name=n) for n in names]
        session.add_all(created)
        session.flush()
        return [RoleId(r.id) for r in created]


def indexed(world: World, kb: KnowledgeBaseId, name: str, content: str) -> DocumentId:
    doc = world.upload(kb, name, content.encode())
    world.index(kb, doc)
    return doc


def general_base(world: World, *roles: RoleId, embedding: EmbeddingChoice | None = None) -> KnowledgeBaseId:
    kb = world.knowledge_base(chunking=GeneralChunking(max_chars=200, overlap_chars=0), embedding=embedding)
    world.knowledge.set_knowledge_base_roles(world.workspace_id, kb, list(roles))
    return kb


def names(result: RetrievalResult) -> list[str]:
    return [chunk.document_name for chunk in result.chunks]


def test_a_role_without_access_gets_nothing_and_a_document_can_narrow_access(
    world: World, retrieval: RetrievalService
) -> None:
    staff, manager, outsider = make_roles(world, "staff", "manager", "outsider")
    kb = general_base(world, staff, manager)
    indexed(world, kb, "leave.txt", LEAVE)
    secret = indexed(world, kb, "secret.txt", SECRET)
    world.knowledge.set_document_roles(world.workspace_id, kb, secret, [manager])

    assert retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=(outsider,)), SECRET).chunks == ()
    assert retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=()), SECRET).chunks == ()
    assert names(retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=(staff,)), SECRET)) == ["leave.txt"]
    assert names(retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=(manager,)), SECRET))[0] == "secret.txt"
    assert (
        names(retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=(outsider, manager)), SECRET))[0]
        == "secret.txt"
    )


def test_hidden_chunks_do_not_take_places_in_top_k(world: World, retrieval: RetrievalService) -> None:
    staff, manager = make_roles(world, "staff", "manager")
    kb = general_base(world, staff, manager)
    for i in range(6):
        doc = indexed(world, kb, f"secret-{i}.txt", f"{SECRET} Bản {i}.")
        world.knowledge.set_document_roles(world.workspace_id, kb, doc, [manager])
    indexed(world, kb, "leave.txt", LEAVE)

    result = retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=(staff,)), SECRET)

    assert names(result) == ["leave.txt"]


def test_another_workspace_finds_nothing(world: World, retrieval: RetrievalService) -> None:
    (staff,) = make_roles(world, "staff")
    kb = general_base(world, staff)
    indexed(world, kb, "leave.txt", LEAVE)

    with pytest.raises(KnowledgeBaseNotFoundError):
        retrieval.retrieve(WorkspaceId(uuid4()), kb, Requester(role_ids=(staff,)), LEAVE)


def test_disabled_documents_and_segments_are_not_found(world: World, retrieval: RetrievalService) -> None:
    (staff,) = make_roles(world, "staff")
    kb = general_base(world, staff)
    leave = indexed(world, kb, "leave.txt", LEAVE)
    salary = indexed(world, kb, "salary.txt", SALARY)

    world.knowledge.set_document_enabled(world.workspace_id, kb, leave, False)
    segment = world.segments(salary)[0]
    world.knowledge.set_segment_enabled(world.workspace_id, kb, salary, SegmentId(segment.id), False)

    assert retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=(staff,)), f"{LEAVE} {SALARY}").chunks == ()

    world.knowledge.set_document_enabled(world.workspace_id, kb, leave, True)
    assert names(retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=(staff,)), LEAVE)) == ["leave.txt"]


def test_hybrid_ranks_the_exact_chunk_first_with_both_scores(world: World, retrieval: RetrievalService) -> None:
    (staff,) = make_roles(world, "staff")
    kb = general_base(world, staff)
    indexed(world, kb, "leave.txt", LEAVE)
    indexed(world, kb, "salary.txt", SALARY)

    result = retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=(staff,)), LEAVE)

    assert result.method is RetrievalMethod.HYBRID
    best = result.chunks[0]
    assert best.document_name == "leave.txt"
    assert best.vector_score == pytest.approx(1.0)
    assert best.keyword_score is not None
    assert best.keyword_score > 0.5
    assert best.score == pytest.approx(0.7 * best.vector_score + 0.3 * best.keyword_score)


def test_full_text_only_bases_search_keywords(world: World, retrieval: RetrievalService) -> None:
    (staff,) = make_roles(world, "staff")
    kb = general_base(world, staff, embedding=EmbeddingChoice())
    indexed(world, kb, "leave.txt", LEAVE)
    indexed(world, kb, "salary.txt", SALARY)

    result = retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=(staff,)), "nghỉ phép")

    assert result.method is RetrievalMethod.FULL_TEXT
    assert names(result) == ["leave.txt"]
    assert result.chunks[0].vector_score is None
    assert world.embedder.calls == []


def test_a_failing_query_embedding_falls_back_to_keywords(world: World, retrieval: RetrievalService) -> None:
    (staff,) = make_roles(world, "staff")
    kb = general_base(world, staff)
    indexed(world, kb, "leave.txt", LEAVE)
    world.embedder.fail_queries = True

    result = retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=(staff,)), "nghỉ phép")

    assert result.method is RetrievalMethod.FULL_TEXT
    assert result.warnings == (RetrievalWarning.QUERY_EMBEDDING_FAILED,)
    assert names(result) == ["leave.txt"]


def test_quotes_and_backslashes_in_the_question_are_plain_tokens(world: World, retrieval: RetrievalService) -> None:
    (staff,) = make_roles(world, "staff")
    kb = general_base(world, staff, embedding=EmbeddingChoice())
    indexed(world, kb, "leave.txt", LEAVE)

    result = retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=(staff,)), "phép' | !(x) \\ :* & 'nghỉ")

    assert names(result) == ["leave.txt"]


def test_parent_child_returns_parents_with_their_matched_children(world: World, retrieval: RetrievalService) -> None:
    (staff,) = make_roles(world, "staff")
    kb = world.knowledge_base(chunking=ParentChildChunking(parent_max_chars=400, child_max_chars=60))
    world.knowledge.set_knowledge_base_roles(world.workspace_id, kb, [staff])
    doc = indexed(world, kb, "handbook.txt", f"{LEAVE} {SALARY}\n\n{SECRET}")
    parents = [s for s in world.segments(doc) if s.parent_id is None]

    result = retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=(staff,)), LEAVE)

    best = result.chunks[0]
    assert best.segment_id in {p.id for p in parents}
    assert LEAVE in best.content
    assert SALARY in best.content
    assert best.children
    assert best.score == max(child.score for child in best.children)
    assert [c.score for c in best.children] == sorted((c.score for c in best.children), reverse=True)
    assert len({c.segment_id for c in result.chunks}) == len(result.chunks)


def test_a_disabled_parent_hides_its_children(world: World, retrieval: RetrievalService) -> None:
    (staff,) = make_roles(world, "staff")
    kb = world.knowledge_base(chunking=ParentChildChunking(parent_max_chars=400, child_max_chars=60))
    world.knowledge.set_knowledge_base_roles(world.workspace_id, kb, [staff])
    doc = indexed(world, kb, "handbook.txt", LEAVE)
    with world.sessions.begin() as session:
        session.execute(
            update(Segment).where(Segment.document_id == doc, Segment.parent_id.is_(None)).values(enabled=False)
        )

    assert retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=(staff,)), LEAVE).chunks == ()


def test_the_score_threshold_applies_after_fusion(world: World, retrieval: RetrievalService) -> None:
    (staff,) = make_roles(world, "staff")
    kb = general_base(world, staff)
    indexed(world, kb, "leave.txt", LEAVE)
    indexed(world, kb, "salary.txt", SALARY)
    with world.sessions.begin() as session:
        settings = {"method": "hybrid", "vector_weight": 0.7, "top_k": 4, "score_threshold": 0.9}
        session.execute(update(KnowledgeBase).where(KnowledgeBase.id == kb).values(retrieval_settings=settings))

    result = retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=(staff,)), LEAVE)

    assert names(result) == ["leave.txt"]
    assert all(chunk.score >= 0.9 for chunk in result.chunks)
    assert RetrievalSettings().score_threshold is None


def test_vectors_above_two_thousand_dimensions_are_searched_through_halfvec(
    world: World, retrieval: RetrievalService
) -> None:
    (staff,) = make_roles(world, "staff")
    world.embedder.dimension = 2048
    kb = general_base(world, staff)
    indexed(world, kb, "leave.txt", LEAVE)
    indexed(world, kb, "salary.txt", SALARY)

    result = retrieval.retrieve(world.workspace_id, kb, Requester(role_ids=(staff,)), SALARY)

    assert names(result)[0] == "salary.txt"
    assert result.chunks[0].vector_score == pytest.approx(1.0, abs=1e-3)
