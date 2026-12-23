"""Per-knowledge-base search index on PostgreSQL with pgvector: dialect-specific SQL lives only here.

One table per knowledge base, `kb_index_<knowledge base id hex>`:

    segment_id    uuid primary key, references segments(id) on delete cascade
    workspace_id  uuid not null
    document_id   uuid not null
    tokens        tsvector not null   -- our own tokens (domain.ingestion.tokens), no Postgres parser
    embedding     vector(<dimension>) -- added with the first vectors; absent in full-text-only bases

`tokens` is built as a positional `tsvector` literal (`to_tsvector_literal`) so documents and
queries share one tokenizer, Chinese and Japanese bigrams survive untouched, and `ts_rank_cd` can
score term proximity; a GIN index serves full-text search. The embedding column gets an HNSW cosine
index; above 2,000 dimensions (pgvector's HNSW limit for `vector`) the index is built on a `halfvec`
cast, which allows up to 4,000.

Every function takes the caller's session and runs inside the caller's transaction, so index
rows change together with the segments they belong to. Table names come only from UUIDs, never
from user input.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from adapters.vector_store.property_filter import property_sql
from domain.knowledge.properties import PropertyCondition

HNSW_VECTOR_MAX_DIMENSIONS = 2000
HNSW_HALFVEC_MAX_DIMENSIONS = 4000
MIN_HNSW_EF_SEARCH = 100
MAX_TSVECTOR_POSITION = 16383
MAX_POSITIONS_PER_LEXEME = 256
MAX_ADJACENT_QUERY_TOKENS = 8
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
                " CAST(:tokens_tsv AS tsvector), CAST(:embedding AS vector))"
            ),
            [_params(r) | {"embedding": _vector_literal(r.embedding or ())} for r in with_vectors],
        )
    if without_vectors:
        session.execute(
            text(
                f"INSERT INTO {table} (segment_id, workspace_id, document_id, tokens)"
                " VALUES (:segment_id, :workspace_id, :document_id, CAST(:tokens_tsv AS tsvector))"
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
        "tokens_tsv": to_tsvector_literal(row.tokens),
    }


def to_tsvector_literal(tokens: Sequence[str]) -> str:
    """Positional PostgreSQL `tsvector` literal (`'tok':1,4 'other':2`) without Postgres stemming."""
    positions: dict[str, list[int]] = {}
    for index, token in enumerate(tokens, start=1):
        if not token:
            continue
        pos = min(index, MAX_TSVECTOR_POSITION)
        bucket = positions.setdefault(token, [])
        if len(bucket) < MAX_POSITIONS_PER_LEXEME and (not bucket or bucket[-1] != pos):
            bucket.append(pos)
    return " ".join(
        f"{_quote_lexeme(token)}:{','.join(str(p) for p in locs)}" for token, locs in sorted(positions.items())
    )


def _vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(repr(float(x)) for x in vector) + "]"


# ---------- search ----------


@dataclass(frozen=True, slots=True)
class SearchFilter:
    """Who searches what. Every search returns only rows that pass all of it."""

    workspace_id: UUID
    knowledge_base_id: UUID
    conditions: tuple[PropertyCondition, ...] = ()
    """On the documents' properties, with `today` already resolved."""


@dataclass(frozen=True, slots=True)
class SearchHit:
    segment_id: UUID
    document_id: UUID
    document_name: str
    content: str
    position: int
    page: int | None
    parent_id: UUID | None
    vector_score: float | None
    heading: str


_ACCESS = """
    FROM {table} i
    JOIN segments s ON s.id = i.segment_id
    LEFT JOIN segments p ON p.id = s.parent_id
    JOIN documents d ON d.id = i.document_id
    WHERE i.workspace_id = :workspace_id
      AND d.workspace_id = :workspace_id
      AND d.knowledge_base_id = :knowledge_base_id
      AND s.enabled AND d.enabled AND (p.id IS NULL OR p.enabled)
      AND {properties}
"""
"""The pre-filter shared by every search: the workspace, the knowledge base, enabled documents, segments, and
parents, and the conditions on document properties."""

_COLUMNS = "i.segment_id, d.id, d.name, s.content, s.position, s.page, s.parent_id, s.heading"


def vector_search(session: Session, where: SearchFilter, query_vector: Sequence[float], limit: int) -> list[SearchHit]:
    """Nearest rows by cosine distance, best first; empty when the table or its vectors are missing.

    The HNSW index is scanned iteratively (pgvector 0.8 `hnsw.iterative_scan`) so the access
    filter cannot leave fewer than `limit` rows while more readable ones exist.
    """
    dimension = embedding_dimension(session, where.knowledge_base_id)
    if dimension is None or dimension != len(query_vector):
        return []
    access, params = _access(where)
    distance = _distance(dimension)
    ef_search = max(MIN_HNSW_EF_SEARCH, limit * 2)
    session.execute(text("SELECT set_config('hnsw.iterative_scan', 'relaxed_order', true)"))
    session.execute(text("SELECT set_config('hnsw.ef_search', :ef_search, true)"), {"ef_search": str(ef_search)})
    rows = session.execute(
        text(
            f"SELECT * FROM (SELECT {_COLUMNS}, {distance} AS distance {access}"
            f" AND i.embedding IS NOT NULL ORDER BY {distance} LIMIT :limit) found"
            " ORDER BY distance, segment_id"
        ),
        params | {"query_vector": _vector_literal(query_vector), "limit": limit},
    ).all()
    return [_hit(row, 1.0 - float(row.distance)) for row in rows]


def keyword_search(
    session: Session,
    where: SearchFilter,
    query_tokens: Sequence[str],
    query_vector: Sequence[float] | None,
    limit: int,
) -> list[SearchHit]:
    """Rows sharing at least one token with the query, ranked by cover density and adjacent bigrams.

    With `query_vector` (and stored vectors of the same dimension) each hit carries its cosine
    similarity too. Empty when the table is missing or the query has no tokens.
    """
    if not query_tokens or not _table_exists(session, where.knowledge_base_id):
        return []
    access, params = _access(where)
    dimension = embedding_dimension(session, where.knowledge_base_id)
    with_vector = query_vector is not None and dimension == len(query_vector)
    vector_column = f"1 - {_distance(dimension or 0)}" if with_vector else "NULL"
    phrase_query = to_adjacent_tsquery_literal(query_tokens)
    params |= {"query": to_tsquery_literal(query_tokens), "limit": limit}
    if with_vector:
        params["query_vector"] = _vector_literal(query_vector or ())
    if phrase_query is not None:
        params["phrase_query"] = phrase_query
        rank_expr = (
            "ts_rank_cd(i.tokens, CAST(:query AS tsquery), 32)"
            " + CASE WHEN i.tokens @@ CAST(:phrase_query AS tsquery)"
            " THEN ts_rank_cd(i.tokens, CAST(:phrase_query AS tsquery), 32) ELSE 0 END"
        )
    else:
        rank_expr = "ts_rank_cd(i.tokens, CAST(:query AS tsquery), 32)"
    rows = session.execute(
        text(
            f"SELECT {_COLUMNS}, {vector_column} AS vector_score, {rank_expr} AS rank"
            f" {access} AND i.tokens @@ CAST(:query AS tsquery)"
            " ORDER BY rank DESC, i.segment_id LIMIT :limit"
        ),
        params,
    ).all()
    return [_hit(row, None if row.vector_score is None else float(row.vector_score)) for row in rows]


def to_tsquery_literal(tokens: Sequence[str]) -> str:
    """`'a' | 'b'` with every token quoted, so the cast keeps tokens as they are (no parser, no stemming)."""
    return " | ".join(_quote_lexeme(token) for token in sorted(set(tokens)) if token)


def to_adjacent_tsquery_literal(tokens: Sequence[str]) -> str | None:
    """`('a' <-> 'b') | ('b' <-> 'c')` for adjacent query token pairs; None when fewer than 2 tokens."""
    capped = [t for t in tokens if t][:MAX_ADJACENT_QUERY_TOKENS]
    pairs = list(dict.fromkeys((capped[i], capped[i + 1]) for i in range(len(capped) - 1)))
    if not pairs:
        return None
    return " | ".join(f"({_quote_lexeme(left)} <-> {_quote_lexeme(right)})" for left, right in pairs)


def _quote_lexeme(token: str) -> str:
    return "'" + token.replace("\\", "\\\\").replace("'", "''") + "'"


def _distance(dimension: int) -> str:
    """The cosine distance expression that matches the HNSW index of this dimension."""
    if dimension <= HNSW_VECTOR_MAX_DIMENSIONS:
        return "(i.embedding <=> CAST(:query_vector AS vector))"
    return f"(i.embedding::halfvec({dimension}) <=> CAST(:query_vector AS halfvec({dimension})))"


def _table_exists(session: Session, knowledge_base_id: UUID) -> bool:
    return bool(
        session.scalar(text("SELECT to_regclass(:table) IS NOT NULL"), {"table": table_name(knowledge_base_id)})
    )


def _access(where: SearchFilter) -> tuple[str, dict[str, object]]:
    """`_ACCESS` for this search, and its parameters."""
    properties, params = property_sql(where.conditions)
    return _ACCESS.format(table=table_name(where.knowledge_base_id), properties=properties), params | {
        "workspace_id": where.workspace_id,
        "knowledge_base_id": where.knowledge_base_id,
    }


def _hit(row: Any, vector_score: float | None) -> SearchHit:
    return SearchHit(
        segment_id=UUID(str(row[0])),
        document_id=UUID(str(row[1])),
        document_name=row[2],
        content=row[3],
        position=row[4],
        page=row[5],
        parent_id=None if row[6] is None else UUID(str(row[6])),
        vector_score=vector_score,
        heading=row[7],
    )
