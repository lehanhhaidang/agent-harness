"""SQL implementation of `GraphStore`. Every query filters by workspace and knowledge base."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, and_, delete, func, or_, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from adapters.vector_store import property_filter
from domain.ingestion.headings import with_heading
from enums.knowledge import ChunkMode, DocumentStatus, GraphStatus, ParentMode
from libs.caller import WorkspaceId
from models import Document, DocumentGraph, KnowledgeBase, KnowledgeGraph, Segment
from repositories.knowledge.knowledge_repository import knowledge_base_settings
from services.knowledge.contracts import DocumentId, KnowledgeBaseId, ParentChildChunking, SegmentId
from services.knowledge_graph.contracts import (
    BuildJob,
    BuildUsage,
    ClearJob,
    GraphJob,
    GraphOverview,
    GraphPassage,
    GraphSettings,
    GraphSpace,
    LivePassage,
    PassageRef,
    RemoveJob,
)
from services.retrieval.contracts import SearchScope

NOT_BUILT = ""
"""An `indexed_version` no document has, so the document waits for a build."""


class SqlGraphStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def settings(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> GraphSettings:
        with self._sessions() as session:
            return _settings(session, workspace_id, kb_id)

    def save_settings(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, settings: GraphSettings) -> None:
        with self._sessions.begin() as session:
            row = _row(session, workspace_id, kb_id)
            if row is None:
                row = KnowledgeGraph(workspace_id=workspace_id, knowledge_base_id=kb_id)
                session.add(row)
            row.enabled = settings.enabled
            row.provider = settings.provider
            row.model = settings.model
            row.guidance = settings.guidance

    def overview(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> GraphOverview:
        with self._sessions() as session:
            settings = _settings(session, workspace_id, kb_id)
            kb = _kb(session, workspace_id, kb_id)
            if kb is None:
                return GraphOverview(settings)
            passages = (
                select(Segment.document_id, func.count().label("passages"))
                .where(*_buildable(kb))
                .group_by(Segment.document_id)
                .subquery()
            )
            rows = session.execute(
                select(Document.indexed_version, DocumentGraph, func.coalesce(passages.c.passages, 0))
                .outerjoin(DocumentGraph, DocumentGraph.document_id == Document.id)
                .outerjoin(passages, passages.c.document_id == Document.id)
                .where(*_belongs(workspace_id, kb_id))
            ).all()
        counts = {"ready": 0, "building": 0, "failed": 0, "waiting": 0, "outdated": 0}
        total = to_build = 0
        failures: list[DocumentGraph] = []
        for indexed_version, graph, passage_count in rows:
            state = _state(indexed_version, graph, settings)
            counts["ready" if state == "outdated" else state] += 1
            counts["outdated"] += state == "outdated"
            total += passage_count
            to_build += 0 if state == "ready" else passage_count
            if state == "failed":
                failures.append(graph)
        latest = max(failures, key=lambda g: g.updated_at, default=None)
        return GraphOverview(
            settings, passages=total, passages_to_build=to_build, error=latest.error if latest else None, **counts
        )

    def next_job(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> GraphJob | None:
        with self._sessions() as session:
            kb = _kb(session, workspace_id, kb_id)
            if kb is None:
                return ClearJob(workspace_id, kb_id)
            embedding = knowledge_base_settings(kb).embedding
            settings = _settings(session, workspace_id, kb_id)
            if kb.embedding_dimension is None or embedding.provider is None:
                # Nothing is searchable by meaning yet, or no longer; indexing asks again.
                built = session.scalar(select(DocumentGraph.id).where(*_states(workspace_id, kb_id)).limit(1))
                return ClearJob(workspace_id, kb_id) if built is not None else None
            space = GraphSpace(workspace_id, kb_id, embedding, kb.embedding_dimension, settings)
            gone = session.scalar(
                select(DocumentGraph.document_id)
                .outerjoin(Document, Document.id == DocumentGraph.document_id)
                .where(*_states(workspace_id, kb_id), Document.id.is_(None))
                .limit(1)
            )
            if gone is not None:
                return RemoveJob(space, DocumentId(gone))
            if not settings.enabled:
                return None
            document = session.scalar(
                select(Document)
                .outerjoin(DocumentGraph, DocumentGraph.document_id == Document.id)
                .where(
                    *_belongs(workspace_id, kb_id),
                    or_(
                        DocumentGraph.id.is_(None),
                        DocumentGraph.indexed_version != Document.indexed_version,
                        # Only the lock's holder builds, so a build found unfinished was abandoned.
                        DocumentGraph.status == GraphStatus.BUILDING,
                    ),
                )
                .order_by(Document.position, Document.id)
                .limit(1)
            )
            if document is None or document.indexed_version is None:
                return None
            segments = session.execute(
                select(Segment.id, Segment.heading, Segment.content)
                .where(*_buildable(kb), Segment.document_id == document.id)
                .order_by(Segment.position)
            ).all()
            passages = tuple(
                GraphPassage(SegmentId(segment_id), with_heading(heading, content))
                for segment_id, heading, content in segments
                if content.strip()
            )
            return BuildJob(space, DocumentId(document.id), document.indexed_version, passages)

    def begin(self, job: BuildJob) -> None:
        with self._sessions.begin() as session:
            row = _document_row(session, job)
            if row is None:
                row = DocumentGraph(
                    workspace_id=job.space.workspace_id,
                    knowledge_base_id=job.space.knowledge_base_id,
                    document_id=job.document_id,
                    status=GraphStatus.BUILDING,
                    indexed_version=job.indexed_version,
                    settings_version=job.space.settings.version,
                )
                session.add(row)
            row.status = GraphStatus.BUILDING
            row.indexed_version = job.indexed_version
            row.settings_version = job.space.settings.version
            row.segment_ids = []
            row.error = None
            row.input_tokens = row.output_tokens = 0

    def finish(self, job: BuildJob, usage: BuildUsage) -> None:
        self._end(
            job,
            status=GraphStatus.READY,
            segment_ids=[str(p.segment_id) for p in job.passages],
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
        )

    def fail(self, job: BuildJob, message: str) -> None:
        self._end(job, status=GraphStatus.ERROR, error=message)

    def postpone(self, job: BuildJob) -> None:
        self._end(job, status=GraphStatus.ERROR, indexed_version=NOT_BUILT)

    def _end(self, job: BuildJob, **values: Any) -> None:
        with self._sessions.begin() as session:
            session.execute(
                update(DocumentGraph)
                .where(
                    *_states(job.space.workspace_id, job.space.knowledge_base_id),
                    DocumentGraph.document_id == job.document_id,
                )
                .values(**values)
            )

    def forget(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, document_id: DocumentId) -> None:
        with self._sessions.begin() as session:
            session.execute(
                delete(DocumentGraph).where(*_states(workspace_id, kb_id), DocumentGraph.document_id == document_id)
            )

    def forget_all(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> None:
        with self._sessions.begin() as session:
            session.execute(delete(DocumentGraph).where(*_states(workspace_id, kb_id)))

    def request_rebuild(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> None:
        with self._sessions.begin() as session:
            version = _settings(session, workspace_id, kb_id).version
            session.execute(
                update(DocumentGraph)
                .where(
                    *_states(workspace_id, kb_id),
                    DocumentGraph.status != GraphStatus.BUILDING,
                    or_(DocumentGraph.status == GraphStatus.ERROR, DocumentGraph.settings_version != version),
                )
                .values(indexed_version=NOT_BUILT)
            )

    def wants(self, job: BuildJob) -> bool:
        workspace_id, kb_id = job.space.workspace_id, job.space.knowledge_base_id
        with self._sessions() as session:
            found = session.scalar(
                select(Document.id)
                .join(KnowledgeGraph, KnowledgeGraph.knowledge_base_id == Document.knowledge_base_id)
                .where(
                    Document.workspace_id == workspace_id,
                    Document.knowledge_base_id == kb_id,
                    Document.id == job.document_id,
                    Document.indexed_version == job.indexed_version,
                    KnowledgeGraph.workspace_id == workspace_id,
                    KnowledgeGraph.enabled.is_(True),
                )
            )
        return found is not None

    def live_passages(self, scope: SearchScope, refs: Sequence[PassageRef]) -> dict[PassageRef, LivePassage]:
        properties, params = property_filter.property_sql(scope.conditions, column="documents.properties")
        with self._sessions() as session:
            states = session.execute(
                select(DocumentGraph.document_id, DocumentGraph.segment_ids).where(
                    *_states(scope.workspace_id, scope.knowledge_base_id),
                    DocumentGraph.document_id.in_({ref.document_id for ref in refs}),
                )
            )
            built = {row.document_id: row.segment_ids for row in states}
            wanted = {
                ref: UUID(built[ref.document_id][ref.index])
                for ref in refs
                if ref.index < len(built.get(ref.document_id, ()))
            }
            rows = session.execute(
                select(Segment, Document.name)
                .join(Document, Document.id == Segment.document_id)
                .where(
                    Segment.workspace_id == scope.workspace_id,
                    Segment.knowledge_base_id == scope.knowledge_base_id,
                    Segment.id.in_(set(wanted.values())),
                    Segment.enabled.is_(True),
                    Document.workspace_id == scope.workspace_id,
                    Document.enabled.is_(True),
                    text(f"({properties})").bindparams(**params),
                )
            ).all()
        found = {segment.id: (segment, name) for segment, name in rows}
        return {ref: _live(*found[segment_id]) for ref, segment_id in wanted.items() if segment_id in found}


def _live(segment: Segment, document_name: str) -> LivePassage:
    return LivePassage(
        segment_id=SegmentId(segment.id),
        document_id=DocumentId(segment.document_id),
        document_name=document_name,
        content=segment.content,
        position=segment.position,
        page=segment.page,
        heading=segment.heading,
    )


def _state(indexed_version: str | None, graph: DocumentGraph | None, settings: GraphSettings) -> str:
    if graph is None or graph.indexed_version != indexed_version:
        return "waiting"
    if graph.status is GraphStatus.BUILDING:
        return "building"
    if graph.status is GraphStatus.ERROR:
        return "failed"
    return "ready" if graph.settings_version == settings.version else "outdated"


def _belongs(workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> tuple[ColumnElement[bool], ...]:
    """Documents that belong in the graph."""
    return (
        Document.workspace_id == workspace_id,
        Document.knowledge_base_id == kb_id,
        Document.status == DocumentStatus.READY,
        Document.enabled.is_(True),
        Document.indexed_version.is_not(None),
    )


def _states(workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> tuple[ColumnElement[bool], ...]:
    return (DocumentGraph.workspace_id == workspace_id, DocumentGraph.knowledge_base_id == kb_id)


def _buildable(kb: KnowledgeBase) -> tuple[ColumnElement[bool], ...]:
    """The segments the model reads: whole chunks or parents, and the children when a parent is a whole document,
    which would be too long for one call."""
    chunking = knowledge_base_settings(kb).chunking
    whole_documents = (
        kb.chunk_mode is ChunkMode.PARENT_CHILD
        and isinstance(chunking, ParentChildChunking)
        and chunking.parent_mode is ParentMode.FULL_DOCUMENT
    )
    return (
        Segment.workspace_id == kb.workspace_id,
        Segment.knowledge_base_id == kb.id,
        Segment.enabled.is_(True),
        Segment.parent_id.is_not(None) if whole_documents else Segment.parent_id.is_(None),
    )


def _kb(session: Session, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> KnowledgeBase | None:
    return session.scalar(
        select(KnowledgeBase).where(and_(KnowledgeBase.workspace_id == workspace_id, KnowledgeBase.id == kb_id))
    )


def _row(session: Session, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> KnowledgeGraph | None:
    return session.scalar(
        select(KnowledgeGraph).where(
            KnowledgeGraph.workspace_id == workspace_id, KnowledgeGraph.knowledge_base_id == kb_id
        )
    )


def _settings(session: Session, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> GraphSettings:
    row = _row(session, workspace_id, kb_id)
    if row is None:
        return GraphSettings()
    return GraphSettings(row.enabled, row.provider, row.model, row.guidance)


def _document_row(session: Session, job: BuildJob) -> DocumentGraph | None:
    return session.scalar(
        select(DocumentGraph).where(
            *_states(job.space.workspace_id, job.space.knowledge_base_id),
            DocumentGraph.document_id == job.document_id,
        )
    )
