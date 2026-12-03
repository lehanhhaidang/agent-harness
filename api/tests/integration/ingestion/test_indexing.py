"""Indexing documents end to end on PostgreSQL with pgvector, with a fake embedder and the built-in reader."""

import hashlib
import math
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session, sessionmaker

from adapters.readers.catalog import build_reader_registry
from adapters.storage.local_file_store import LocalFileStore
from adapters.vector_store.pgvector_index import table_name
from enums.knowledge import DocumentStatus, ParentMode
from libs.caller import AccountId, WorkspaceId
from models import Account, Document, KnowledgeBase, Segment, Workspace
from repositories.ingestion.index_repository import SqlIndexStore
from repositories.knowledge.knowledge_repository import SqlKnowledgeStore
from services.embeddings.contracts import EmbeddedTexts
from services.files.contracts import FileKey, StoredFile
from services.ingestion.indexing import IndexingService, IndexOutcome
from services.knowledge.contracts import (
    ChunkSettings,
    DocumentId,
    EmbeddingChoice,
    GeneralChunking,
    KnowledgeBaseId,
    KnowledgeBaseSettings,
    NewDocument,
    ParentChildChunking,
)

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "documents"
TEXT = (
    "Chính sách nghỉ phép. Nhân viên được nghỉ phép 12 ngày mỗi năm.\n\n"
    "Employees get twelve days of paid leave per year.\n\n"
    "员工每年享有十二天带薪年假。社員は毎年十二日の有給休暇を取得できます。"
)


@dataclass
class FakeEmbedder:
    """Deterministic unit vectors; records every text it embeds."""

    dimension: int = 8
    calls: list[list[str]] = field(default_factory=list)
    on_embed: object = None

    def embed_documents(
        self,
        workspace_id: WorkspaceId,
        provider: str,
        model: str,
        texts: Sequence[str],
        knowledge_base_id: UUID | None = None,
    ) -> EmbeddedTexts:
        self.calls.append(list(texts))
        if callable(self.on_embed):
            self.on_embed()
        vectors = [_vector(t, self.dimension) for t in texts]
        return EmbeddedTexts(vectors=vectors, billed_tokens=len(texts) * 3, cached=0)


def _vector(text_value: str, dimension: int) -> tuple[float, ...]:
    seed = hashlib.sha256(text_value.encode()).digest()
    raw = [((seed[i % len(seed)] + i) % 17) + 1.0 for i in range(dimension)]
    norm = math.sqrt(sum(x * x for x in raw))
    return tuple(x / norm for x in raw)


class AlwaysFree:
    def acquire(self, doc_id: DocumentId) -> "AlwaysFree":
        return self

    def release(self) -> None:
        return None


@dataclass
class World:
    sessions: sessionmaker[Session]
    files: LocalFileStore
    knowledge: SqlKnowledgeStore
    embedder: FakeEmbedder
    service: IndexingService
    workspace_id: WorkspaceId
    account_id: AccountId

    def knowledge_base(
        self,
        chunking: ChunkSettings | None = None,
        embedding: EmbeddingChoice | None = None,
    ) -> KnowledgeBaseId:
        settings = KnowledgeBaseSettings(
            name=f"KB {uuid4()}",
            chunking=chunking or GeneralChunking(),
            embedding=embedding if embedding is not None else EmbeddingChoice("fake", "fake-small"),
        )
        return self.knowledge.create_knowledge_base(self.workspace_id, settings).id

    def upload(self, kb_id: KnowledgeBaseId, name: str, data: bytes) -> DocumentId:
        extension = name.rsplit(".", 1)[-1]
        key = FileKey(f"files/{self.workspace_id}/{uuid4()}.{extension}")
        self.files.save(key, data)
        stored = StoredFile(
            key=key,
            workspace_id=self.workspace_id,
            filename=name,
            extension=extension,
            size_bytes=len(data),
            content_hash=hashlib.sha256(data).hexdigest(),
        )
        record = self.knowledge.add_document(
            self.workspace_id, kb_id, NewDocument(file=stored, name=name, created_by=self.account_id)
        )
        return record.id

    def index(self, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> IndexOutcome:
        return self.service.index(self.workspace_id, kb_id, doc_id)

    def document(self, doc_id: DocumentId) -> Document:
        with self.sessions() as session:
            row = session.get(Document, doc_id)
            assert row is not None
            return row

    def segments(self, doc_id: DocumentId) -> list[Segment]:
        with self.sessions() as session:
            return list(
                session.scalars(select(Segment).where(Segment.document_id == doc_id).order_by(Segment.position))
            )

    def index_rows(self, kb_id: KnowledgeBaseId) -> list[tuple]:
        with self.sessions() as session:
            columns = "segment_id, tsvector_to_array(tokens)"
            if self.has_embedding_column(kb_id):
                columns += ", embedding IS NOT NULL"
            return [tuple(r) for r in session.execute(text(f"SELECT {columns} FROM {table_name(kb_id)}"))]

    def has_embedding_column(self, kb_id: KnowledgeBaseId) -> bool:
        with self.sessions() as session:
            return bool(
                session.scalar(
                    text(
                        "SELECT count(*) FROM information_schema.columns"
                        " WHERE table_name = :t AND column_name = 'embedding'"
                    ),
                    {"t": table_name(kb_id)},
                )
            )


@pytest.fixture
def world(session_factory: sessionmaker[Session], tmp_path: Path) -> World:
    with session_factory.begin() as session:
        workspace = Workspace(name="Default")
        account = Account(email=f"{uuid4()}@example.com", name="Admin", password_hash="hash")
        session.add_all([workspace, account])
        session.flush()
        workspace_id, account_id = WorkspaceId(workspace.id), AccountId(account.id)
    files = LocalFileStore(tmp_path)
    embedder = FakeEmbedder()
    service = IndexingService(
        store=SqlIndexStore(session_factory),
        locks=AlwaysFree(),
        files=files,
        readers=build_reader_registry(),
        embedder=embedder,
    )
    return World(
        session_factory, files, SqlKnowledgeStore(session_factory), embedder, service, workspace_id, account_id
    )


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
    kb = world.knowledge_base()
    pdf = world.upload(kb, "four.pdf", (FIXTURES / "four_languages.pdf").read_bytes())
    scan = world.upload(kb, "scan.pdf", (FIXTURES / "scan_no_text.pdf").read_bytes())

    assert world.index(kb, pdf) is IndexOutcome.INDEXED
    assert world.index(kb, scan) is IndexOutcome.FAILED

    assert [s.page for s in world.segments(pdf)] == [1, 2, 3, 4]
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
