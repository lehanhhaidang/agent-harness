"""SQL implementation of `SearchIndex` on PostgreSQL with pgvector.

Preserves the central invariant: every search applies the scope's workspace, the enabled flags,
and read access by role ID inside the same SQL query (`pgvector_index._ACCESS`), so rows a role
may not read are never candidates. Parents are loaded only for children that passed that filter.
"""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from adapters.vector_store import pgvector_index
from models import Segment
from services.knowledge.contracts import DocumentId, SegmentId
from services.retrieval.contracts import Candidate, ParentSegment, SearchScope


class SqlSearchIndex:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def can_read(self, scope: SearchScope) -> bool:
        with self._sessions() as session:
            return pgvector_index.can_read(session, _filter(scope))

    def vector_search(self, scope: SearchScope, query_vector: Sequence[float], limit: int) -> list[Candidate]:
        with self._sessions() as session:
            hits = pgvector_index.vector_search(session, _filter(scope), query_vector, limit)
        return [_candidate(hit) for hit in hits]

    def keyword_search(
        self, scope: SearchScope, query_tokens: Sequence[str], query_vector: Sequence[float] | None, limit: int
    ) -> list[Candidate]:
        with self._sessions() as session:
            hits = pgvector_index.keyword_search(session, _filter(scope), query_tokens, query_vector, limit)
        return [_candidate(hit) for hit in hits]

    def parents(self, scope: SearchScope, parent_ids: Sequence[SegmentId]) -> list[ParentSegment]:
        if not parent_ids:
            return []
        with self._sessions() as session:
            rows = session.scalars(
                select(Segment).where(
                    Segment.workspace_id == scope.workspace_id,
                    Segment.knowledge_base_id == scope.knowledge_base_id,
                    Segment.id.in_(parent_ids),
                    Segment.enabled.is_(True),
                )
            ).all()
        return [
            ParentSegment(segment_id=SegmentId(row.id), content=row.content, position=row.position, page=row.page)
            for row in rows
        ]


def _filter(scope: SearchScope) -> pgvector_index.SearchFilter:
    return pgvector_index.SearchFilter(
        workspace_id=scope.workspace_id, knowledge_base_id=scope.knowledge_base_id, role_ids=scope.role_ids
    )


def _candidate(hit: pgvector_index.SearchHit) -> Candidate:
    return Candidate(
        segment_id=SegmentId(hit.segment_id),
        document_id=DocumentId(hit.document_id),
        document_name=hit.document_name,
        content=hit.content,
        position=hit.position,
        page=hit.page,
        parent_id=None if hit.parent_id is None else SegmentId(hit.parent_id),
        vector_score=hit.vector_score,
    )
