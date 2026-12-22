"""SQL implementation of `SearchIndex` on PostgreSQL with pgvector.

Preserves the central invariant: every search applies the scope's workspace, knowledge base, the enabled
flags, and the property conditions inside the same SQL query (`pgvector_index._ACCESS`). Parents are loaded
only for children that passed that filter.
"""

from collections.abc import Sequence

from sqlalchemy import and_, or_, select, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.sql.elements import ColumnElement

from adapters.vector_store import pgvector_index, property_filter
from models import Document, Segment
from services.knowledge.contracts import DocumentId, KnowledgeBaseId, SegmentId
from services.retrieval.contracts import Candidate, ContextWindow, ParentSegment, RetrievedChunk, SearchScope


class SqlSearchIndex:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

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
            ParentSegment(
                segment_id=SegmentId(row.id),
                content=row.content,
                position=row.position,
                page=row.page,
                heading=row.heading,
            )
            for row in rows
        ]

    def values_in_use(self, scope: SearchScope, names: Sequence[str], limit: int) -> dict[str, list[str]]:
        with self._sessions() as session:
            return property_filter.values_in_use(
                session, (scope.workspace_id, scope.knowledge_base_id), names, scope.conditions, limit
            )

    def read_context(self, window: ContextWindow) -> list[RetrievedChunk]:
        """Neighbors are counted, not computed from positions: in parent-child bases the children of a parent
        take the positions up to the next parent."""
        if not window.knowledge_base_ids:
            return []
        readable = (
            select(Segment, Document.name)
            .join(Document, Document.id == Segment.document_id)
            .where(
                Segment.workspace_id == window.workspace_id,
                Document.workspace_id == window.workspace_id,
                _readable_bases(window),
                Segment.document_id == window.document_id,
                Document.enabled.is_(True),
                Segment.enabled.is_(True),
                Segment.parent_id.is_(None),
            )
        )
        upto = readable.where(Segment.position <= window.position).order_by(Segment.position.desc())
        following = readable.where(Segment.position > window.position).order_by(Segment.position.asc())
        with self._sessions() as session:
            head = session.execute(upto.limit(max(0, window.before) + 1)).all()
            tail = session.execute(following.limit(max(0, window.after))).all()
        rows = [*reversed(head), *tail]
        return [
            RetrievedChunk(
                knowledge_base_id=KnowledgeBaseId(segment.knowledge_base_id),
                document_id=DocumentId(segment.document_id),
                document_name=document_name,
                segment_id=SegmentId(segment.id),
                content=segment.content,
                position=segment.position,
                page=segment.page,
                score=1.0,
                vector_score=None,
                keyword_score=None,
                heading=segment.heading,
            )
            for segment, document_name in rows
        ]


def _readable_bases(window: ContextWindow) -> ColumnElement[bool]:
    """The document is in one of the bases and passes that base's conditions."""
    choices = []
    for index, kb_id in enumerate(window.knowledge_base_ids):
        properties, params = property_filter.property_sql(
            window.filters.get(kb_id, ()), column="documents.properties", prefix=f"base_{index}"
        )
        choices.append(and_(Document.knowledge_base_id == kb_id, text(f"({properties})").bindparams(**params)))
    return or_(*choices)


def _filter(scope: SearchScope) -> pgvector_index.SearchFilter:
    return pgvector_index.SearchFilter(
        workspace_id=scope.workspace_id, knowledge_base_id=scope.knowledge_base_id, conditions=scope.conditions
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
        heading=hit.heading,
    )
