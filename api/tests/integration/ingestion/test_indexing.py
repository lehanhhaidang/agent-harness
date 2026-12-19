"""Indexing documents end to end on PostgreSQL with pgvector, with a fake embedder and the built-in reader."""

import threading
from pathlib import Path

import pytest
from sqlalchemy import text, update
from sqlalchemy.orm import Session, sessionmaker

from adapters.vector_store.pgvector_index import table_name
from enums.knowledge import DocumentStatus, ParentMode
from models import KnowledgeBase
from services.ingestion.indexing import IndexOutcome
from services.knowledge.contracts import (
    DocumentId,
    EmbeddingChoice,
    GeneralChunking,
    KnowledgeBaseSettings,
    ParentChildChunking,
)
from tests.integration.knowledge_world import World, build_world

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "documents"
TEXT = (
    "Chính sách nghỉ phép. Nhân viên được nghỉ phép 12 ngày mỗi năm.\n\n"
    "Employees get twelve days of paid leave per year.\n\n"
    "员工每年享有十二天带薪年假。社員は毎年十二日の有給休暇を取得できます。"
)


@pytest.fixture
def world(session_factory: sessionmaker[Session], tmp_path: Path) -> World:
    return build_world(session_factory, tmp_path)


def test_a_document_is_segmented_embedded_and_keyword_indexed(world: World) -> None:
    kb = world.knowledge_base(chunking=GeneralChunking(max_chars=80, overlap_chars=0))
    doc = world.upload(kb, "policy.txt", TEXT.encode())

    assert world.index(kb, doc) is IndexOutcome.INDEXED

    document = world.document(doc)
    segments = world.segments(doc)
    rows = world.index_rows(kb)
    assert (document.status, document.error, document.warnings) == (DocumentStatus.READY, None, [])
    assert document.segment_count == len(segments) >= 3
    assert document.embedding_tokens == len(segments) * 3
    assert len(rows) == len(segments)
    assert all(has_vector for _, _, has_vector in rows)
    tokens = {token for _, lexemes, _ in rows for token in lexemes}
    assert {"nghỉ", "phép", "employees", "年假", "有給"} <= tokens
    with world.sessions() as session:
        stored = session.get(KnowledgeBase, kb)
        assert stored is not None
        assert stored.embedding_dimension == 8


def test_indexing_again_without_changes_does_nothing(world: World) -> None:
    kb = world.knowledge_base()
    doc = world.upload(kb, "policy.txt", TEXT.encode())
    world.index(kb, doc)
    calls = len(world.embedder.calls)

    assert world.index(kb, doc) is IndexOutcome.UNCHANGED
    assert len(world.embedder.calls) == calls


def test_without_an_embedding_model_the_document_is_keyword_only(world: World) -> None:
    kb = world.knowledge_base(embedding=EmbeddingChoice())
    doc = world.upload(kb, "policy.txt", TEXT.encode())

    assert world.index(kb, doc) is IndexOutcome.INDEXED

    assert world.document(doc).warnings == ["no_embedding_model"]
    assert world.embedder.calls == []
    assert not world.has_embedding_column(kb)
    assert world.index_rows(kb)


def test_parent_child_indexes_only_children(world: World) -> None:
    kb = world.knowledge_base(chunking=ParentChildChunking(parent_max_chars=200, child_max_chars=60))
    doc = world.upload(kb, "policy.txt", TEXT.encode())

    world.index(kb, doc)

    segments = world.segments(doc)
    parents = [s for s in segments if s.parent_id is None]
    children = [s for s in segments if s.parent_id is not None]
    assert parents
    assert children
    assert {s.parent_id for s in children} <= {p.id for p in parents}
    assert {row[0] for row in world.index_rows(kb)} == {c.id for c in children}
    assert world.document(doc).segment_count == len(parents)


def test_full_document_parent(world: World) -> None:
    kb = world.knowledge_base(chunking=ParentChildChunking(parent_mode=ParentMode.FULL_DOCUMENT, child_max_chars=60))
    doc = world.upload(kb, "policy.txt", TEXT.encode())

    world.index(kb, doc)

    parents = [s for s in world.segments(doc) if s.parent_id is None]
    assert len(parents) == 1
    assert "Employees" in parents[0].content


def test_pdf_pages_are_kept_and_a_scan_fails_with_a_message(world: World) -> None:
    kb = world.knowledge_base(chunking=GeneralChunking(max_chars=60, overlap_chars=0))
    pdf = world.upload(kb, "four.pdf", (FIXTURES / "four_languages.pdf").read_bytes())
    scan = world.upload(kb, "scan.pdf", (FIXTURES / "scan_no_text.pdf").read_bytes())

    assert world.index(kb, pdf) is IndexOutcome.INDEXED
    assert world.index(kb, scan) is IndexOutcome.FAILED

    segments = world.segments(pdf)
    assert [s.page for s in segments] == [1, 2, 3]
    assert "員工" in segments[2].content
    assert "社員" in segments[2].content
    failed = world.document(scan)
    assert failed.status is DocumentStatus.ERROR
    assert failed.error is not None
    assert "Docling" in failed.error


def test_a_change_during_indexing_discards_the_stale_result(world: World) -> None:
    kb = world.knowledge_base()
    doc = world.upload(kb, "policy.txt", TEXT.encode())

    def switch_model() -> None:
        with world.sessions.begin() as session:
            session.execute(update(KnowledgeBase).where(KnowledgeBase.id == kb).values(embedding_model="fake-large"))

    world.embedder.on_embed = switch_model

    assert world.index(kb, doc) is IndexOutcome.STALE
    assert world.segments(doc) == []
    assert world.document(doc).status is DocumentStatus.EMBEDDING


def test_a_new_dimension_rebuilds_the_column_and_large_ones_use_halfvec(world: World) -> None:
    kb = world.knowledge_base()
    doc = world.upload(kb, "policy.txt", TEXT.encode())
    world.index(kb, doc)
    world.embedder.dimension = 3072
    world.knowledge.update_knowledge_base(
        world.workspace_id, kb, KnowledgeBaseSettings(name="Bigger", embedding=EmbeddingChoice("fake", "fake-large"))
    )

    assert world.index(kb, doc) is IndexOutcome.INDEXED

    with world.sessions() as session:
        stored = session.get(KnowledgeBase, kb)
        assert stored is not None
        assert stored.embedding_dimension == 3072
        definition = session.scalar(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = :n"), {"n": f"{table_name(kb)}_embedding"}
        )
    assert definition is not None
    assert "halfvec" in definition
    assert all(has_vector for _, _, has_vector in world.index_rows(kb))


def test_deleting_removes_index_rows_and_the_table(world: World) -> None:
    kb = world.knowledge_base()
    first = world.upload(kb, "a.txt", TEXT.encode())
    second = world.upload(kb, "b.txt", b"Only one line here.")
    world.index(kb, first)
    world.index(kb, second)

    world.knowledge.delete_document(world.workspace_id, kb, first)
    assert {row[0] for row in world.index_rows(kb)} == {s.id for s in world.segments(second)}

    world.knowledge.delete_knowledge_base(world.workspace_id, kb)
    with world.sessions() as session:
        assert session.scalar(text("SELECT to_regclass(:t)"), {"t": table_name(kb)}) is None


def test_requeue_forces_indexing_again(world: World) -> None:
    kb = world.knowledge_base()
    doc = world.upload(kb, "policy.txt", TEXT.encode())
    world.index(kb, doc)

    requeued = world.knowledge.requeue_document(world.workspace_id, kb, doc)

    assert requeued.status is DocumentStatus.QUEUED
    assert world.index(kb, doc) is IndexOutcome.INDEXED
    assert world.document(doc).status is DocumentStatus.READY


def test_first_documents_of_a_base_can_be_indexed_at_the_same_time(world: World) -> None:
    """Two workers creating the base's table and embedding column at once must both succeed."""
    kb = world.knowledge_base()
    first = world.upload(kb, "a.txt", TEXT.encode())
    second = world.upload(kb, "b.txt", "Một tài liệu khác. Another document.".encode())
    both_embedded = threading.Barrier(2, timeout=10)
    world.embedder.on_embed = both_embedded.wait
    outcomes: dict[DocumentId, IndexOutcome] = {}

    def index(doc: DocumentId) -> None:
        outcomes[doc] = world.index(kb, doc)

    threads = [threading.Thread(target=index, args=(doc,)) for doc in (first, second)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert outcomes == {first: IndexOutcome.INDEXED, second: IndexOutcome.INDEXED}
    assert {world.document(d).status for d in (first, second)} == {DocumentStatus.READY}
    assert all(has_vector for _, _, has_vector in world.index_rows(kb))
