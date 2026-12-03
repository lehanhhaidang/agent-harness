"""Per-knowledge-base search index on PostgreSQL with pgvector: dialect-specific SQL lives only here.

One table per knowledge base, `kb_index_<knowledge base id hex>`:

    segment_id    uuid primary key, references segments(id) on delete cascade
    workspace_id  uuid not null
    document_id   uuid not null
    tokens        tsvector not null   -- our own tokens (domain.ingestion.tokens), no Postgres parser
    embedding     vector(<dimension>) -- added with the first vectors; absent in full-text-only bases

`tokens` is built with `array_to_tsvector`, so documents and queries share one tokenizer and
Chinese and Japanese bigrams survive untouched; a GIN index serves full-text search. The
embedding column gets an HNSW cosine index; above 2,000 dimensions (pgvector's HNSW limit for
`vector`) the index is built on a `halfvec` cast, which allows up to 4,000.

Every function takes the caller's session and runs inside the caller's transaction, so index
rows change together with the segments they belong to. Table names come only from UUIDs, never
from user input.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

HNSW_VECTOR_MAX_DIMENSIONS = 2000
HNSW_HALFVEC_MAX_DIMENSIONS = 4000
ADVISORY_LOCK_SPACE = 0x6B62
"""First key of the two-key advisory locks taken here ("kb"), apart from other advisory lock users."""


@dataclass(frozen=True, slots=True)
class IndexRow:
    segment_id: UUID
    workspace_id: UUID
    document_id: UUID
    tokens: Sequence[str]
    embedding: Sequence[float] | None


def table_name(knowledge_base_id: UUID) -> str:
    return f"kb_index_{knowledge_base_id.hex}"


def ensure_table(session: Session, knowledge_base_id: UUID) -> None:
    """Create the extension and the table if missing, and lock the table's schema for this transaction.

    `IF NOT EXISTS` is not safe against concurrent creators in PostgreSQL (two workers indexing
    the first documents of a base both try, and one fails on a unique violation), so creation is
    serialized with transaction-level advisory locks: one for the extension, one per knowledge
    base. The per-base lock is held until commit, so concurrent saves to one base also apply
    column changes one after another.
    """
    table = table_name(knowledge_base_id)
    if not session.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")):
        session.execute(text("SELECT pg_advisory_xact_lock(:space, 0)"), {"space": ADVISORY_LOCK_SPACE})
        session.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    session.execute(
        text("SELECT pg_advisory_xact_lock(:space, hashtext(:table))"),
        {"space": ADVISORY_LOCK_SPACE, "table": table},
    )
    session.execute(
        text(
            f"CREATE TABLE IF NOT EXISTS {table} ("
            " segment_id uuid PRIMARY KEY REFERENCES segments(id) ON DELETE CASCADE,"
            " workspace_id uuid NOT NULL,"
            " document_id uuid NOT NULL,"
            " tokens tsvector NOT NULL)"
        )
    )
    session.execute(text(f"CREATE INDEX IF NOT EXISTS {table}_tokens ON {table} USING gin (tokens)"))
    session.execute(text(f"CREATE INDEX IF NOT EXISTS {table}_document ON {table} (workspace_id, document_id)"))


def embedding_dimension(session: Session, knowledge_base_id: UUID) -> int | None:
    """The dimension of the table's embedding column, or None when it has none (or no table)."""
    row = session.execute(
        text(
            "SELECT atttypmod FROM pg_attribute"
            " WHERE attrelid = to_regclass(:table) AND attname = 'embedding' AND NOT attisdropped"
        ),
        {"table": table_name(knowledge_base_id)},
    ).first()
    return int(row[0]) if row is not None and row[0] > 0 else None


def ensure_embedding_column(session: Session, knowledge_base_id: UUID, dimension: int) -> None:
    """Give the table an embedding column of `dimension`, replacing one of another dimension.

    Replacing drops every stored vector; callers only do it when the embedding model changed and
    every document is being embedded again. Raises `ValueError` above 4,000 dimensions.
    """
    if not 0 < dimension <= HNSW_HALFVEC_MAX_DIMENSIONS:
        raise ValueError(f"embedding dimension {dimension} is outside 1..{HNSW_HALFVEC_MAX_DIMENSIONS}")
    current = embedding_dimension(session, knowledge_base_id)
    if current == dimension:
        return
    table = table_name(knowledge_base_id)
    if current is not None:
        session.execute(text(f"ALTER TABLE {table} DROP COLUMN embedding"))
    session.execute(text(f"ALTER TABLE {table} ADD COLUMN embedding vector({dimension})"))
    if dimension <= HNSW_VECTOR_MAX_DIMENSIONS:
        target, ops = "embedding", "vector_cosine_ops"
    else:
        target, ops = f"(embedding::halfvec({dimension}))", "halfvec_cosine_ops"
    session.execute(text(f"CREATE INDEX {table}_embedding ON {table} USING hnsw ({target} {ops})"))


def insert_rows(session: Session, knowledge_base_id: UUID, rows: Sequence[IndexRow]) -> None:
    """Insert rows; the embedding column must exist when any row carries a vector."""
    if not rows:
        return
    table = table_name(knowledge_base_id)
    with_vectors = [r for r in rows if r.embedding is not None]
    without_vectors = [r for r in rows if r.embedding is None]
    if with_vectors:
        session.execute(
            text(
                f"INSERT INTO {table} (segment_id, workspace_id, document_id, tokens, embedding)"
                " VALUES (:segment_id, :workspace_id, :document_id,"
                " array_to_tsvector(CAST(:tokens AS text[])), CAST(:embedding AS vector))"
            ),
            [_params(r) | {"embedding": _vector_literal(r.embedding or ())} for r in with_vectors],
        )
    if without_vectors:
        session.execute(
            text(
                f"INSERT INTO {table} (segment_id, workspace_id, document_id, tokens)"
                " VALUES (:segment_id, :workspace_id, :document_id, array_to_tsvector(CAST(:tokens AS text[])))"
            ),
            [_params(r) for r in without_vectors],
        )


def drop_table(session: Session, knowledge_base_id: UUID) -> None:
    session.execute(text(f"DROP TABLE IF EXISTS {table_name(knowledge_base_id)}"))


def _params(row: IndexRow) -> dict[str, object]:
    return {
        "segment_id": row.segment_id,
        "workspace_id": row.workspace_id,
        "document_id": row.document_id,
        "tokens": sorted(set(row.tokens)),
    }


def _vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(repr(float(x)) for x in vector) + "]"
