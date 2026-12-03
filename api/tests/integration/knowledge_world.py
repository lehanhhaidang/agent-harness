"""A workspace with a knowledge store, the indexing service, and a fake embedder, for integration tests."""

import hashlib
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from adapters.readers.catalog import build_reader_registry
from adapters.storage.local_file_store import LocalFileStore
from adapters.vector_store.pgvector_index import table_name
from libs.caller import AccountId, WorkspaceId
from models import Account, Document, Segment, Workspace
from repositories.ingestion.index_repository import SqlIndexStore
from repositories.knowledge.knowledge_repository import SqlKnowledgeStore
from services.embeddings.contracts import EmbeddedTexts, EmbeddingUnavailableError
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
)


@dataclass
class FakeEmbedder:
    """Deterministic unit vectors; records every text it embeds."""

    dimension: int = 8
    calls: list[list[str]] = field(default_factory=list)
    on_embed: object = None
    fail_queries: bool = False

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

    def embed_query(self, workspace_id: WorkspaceId, provider: str, model: str, text: str) -> EmbeddedTexts:
        """The same vector a document with exactly this text gets."""
        if self.fail_queries:
            raise EmbeddingUnavailableError("down")
        return EmbeddedTexts(vectors=[_vector(text, self.dimension)], billed_tokens=1, cached=0)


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


def build_world(session_factory: sessionmaker[Session], tmp_path: Path) -> World:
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
