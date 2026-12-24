"""SQL implementation of `PassageSource`. Every statement filters by `workspace_id`."""

import secrets
from collections.abc import Mapping, Sequence

from sqlalchemy import ColumnElement, String, and_, cast, func, or_, select, text
from sqlalchemy.orm import Session, sessionmaker

from adapters.vector_store import property_filter
from enums.knowledge import DocumentStatus
from libs.caller import WorkspaceId
from models import Document, Segment
from services.evaluation.generation_contracts import Passage, PassageScope
from services.knowledge.contracts import DocumentId, KnowledgeBaseId, SegmentId

MIN_PASSAGE_CHARS = 200
SEED_BYTES = 8


class SqlPassageSource:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def has_documents(
        self, workspace_id: WorkspaceId, bases: Sequence[KnowledgeBaseId], documents: Sequence[DocumentId]
    ) -> bool:
        wanted = set(documents)
        statement = select(func.count(Document.id)).where(
            Document.workspace_id == workspace_id, Document.knowledge_base_id.in_(bases), Document.id.in_(wanted)
        )
        with self._sessions() as session:
            return session.scalar(statement) == len(wanted)

    def pick(
        self,
        workspace_id: WorkspaceId,
        scopes: Sequence[PassageScope],
        documents: Sequence[DocumentId] | None,
        limit: int,
    ) -> list[SegmentId]:
        """The first passage of every document, then the second ones, so a long document does not take every place."""
        seed = secrets.token_hex(SEED_BYTES)
        shuffled = func.md5(func.concat(cast(Segment.id, String), seed))
        turn = func.row_number().over(partition_by=Segment.document_id, order_by=shuffled)
        statement = (
            select(Segment.id)
            .join(Document, Document.id == Segment.document_id)
            .where(
                Segment.workspace_id == workspace_id,
                Document.workspace_id == workspace_id,
                Document.enabled.is_(True),
                Document.status == DocumentStatus.READY,
                Segment.enabled.is_(True),
                Segment.parent_id.is_(None),
                Segment.char_count >= MIN_PASSAGE_CHARS,
                _in_scope(scopes),
            )
            .order_by(turn, shuffled)
            .limit(limit)
        )
        if documents is not None:
            statement = statement.where(Document.id.in_(documents))
        with self._sessions() as session:
            return [SegmentId(segment_id) for segment_id in session.scalars(statement)]

    def read(self, workspace_id: WorkspaceId, segment_ids: Sequence[SegmentId]) -> Mapping[SegmentId, Passage]:
        statement = (
            select(Segment.id, Document.name, Segment.heading, Segment.content)
            .join(Document, Document.id == Segment.document_id)
            .where(
                Segment.workspace_id == workspace_id,
                Segment.id.in_(segment_ids),
                Segment.enabled.is_(True),
                Document.enabled.is_(True),
            )
        )
        with self._sessions() as session:
            return {
                SegmentId(row_id): Passage(SegmentId(row_id), name, heading, content)
                for row_id, name, heading, content in session.execute(statement)
            }


def _in_scope(scopes: Sequence[PassageScope]) -> ColumnElement[bool]:
    choices = []
    for index, scope in enumerate(scopes):
        properties, params = property_filter.property_sql(
            scope.conditions, column="documents.properties", prefix=f"base_{index}"
        )
        choices.append(
            and_(Document.knowledge_base_id == scope.knowledge_base_id, text(f"({properties})").bindparams(**params))
        )
    return or_(*choices)
