"""Settings, building, and searching of knowledge graphs.

Building is reconciliation: `sync_next` compares the knowledge base with its graph and does one thing about the
first difference, so a lost, repeated, or late task never leaves the graph wrong.
"""

import logging
from dataclasses import dataclass

from libs.caller import AdminCaller, WorkspaceId
from services.knowledge.contracts import KnowledgeBaseId, KnowledgeBaseRecord, SegmentId
from services.knowledge_graph.contracts import (
    MAX_GUIDANCE_CHARS,
    BuildJob,
    ClearJob,
    GraphEngine,
    GraphEngineError,
    GraphLock,
    GraphModels,
    GraphOverview,
    GraphQueue,
    GraphSettings,
    GraphSpace,
    GraphStore,
    InvalidGraphSettingsError,
    LivePassage,
    PassageRef,
    RemoveJob,
    SyncOutcome,
)
from services.retrieval.contracts import GraphContext, KnowledgeBases, KnowledgeRelation, RetrievedChunk, SearchScope

logger = logging.getLogger(__name__)

UNEXPECTED_FAILURE = "Reading this document for the graph failed unexpectedly. Try building it again."
RELATION_CANDIDATES = 40
MAX_RELATIONS = 12


@dataclass(frozen=True, slots=True)
class KnowledgeGraphService:
    knowledge_bases: KnowledgeBases
    store: GraphStore
    engine: GraphEngine
    lock: GraphLock
    queue: GraphQueue
    models: GraphModels

    # ---------- admin ----------

    def overview(self, caller: AdminCaller, kb_id: KnowledgeBaseId) -> GraphOverview:
        """Raises `KnowledgeBaseNotFoundError`."""
        self.knowledge_bases.get_knowledge_base(caller.workspace_id, kb_id)
        return self.store.overview(caller.workspace_id, kb_id)

    def save(self, caller: AdminCaller, kb_id: KnowledgeBaseId, settings: GraphSettings) -> GraphOverview:
        """Turning the graph on queues every document that is not in it. Changing the model or the guidance
        leaves built documents as they are until `rebuild`.

        Raises `KnowledgeBaseNotFoundError` or `InvalidGraphSettingsError`.
        """
        kb = self.knowledge_bases.get_knowledge_base(caller.workspace_id, kb_id)
        checked = self._checked(caller, kb, settings)
        self.store.save_settings(caller.workspace_id, kb_id, checked)
        if checked.enabled:
            self.queue.enqueue(caller.workspace_id, kb_id)
        return self.store.overview(caller.workspace_id, kb_id)

    def rebuild(self, caller: AdminCaller, kb_id: KnowledgeBaseId) -> GraphOverview:
        """Build failed and outdated documents again."""
        self.knowledge_bases.get_knowledge_base(caller.workspace_id, kb_id)
        if not self.store.settings(caller.workspace_id, kb_id).enabled:
            raise InvalidGraphSettingsError("Turn the knowledge graph on first.")
        self.store.request_rebuild(caller.workspace_id, kb_id)
        self.queue.enqueue(caller.workspace_id, kb_id)
        return self.store.overview(caller.workspace_id, kb_id)

    def _checked(self, caller: AdminCaller, kb: KnowledgeBaseRecord, settings: GraphSettings) -> GraphSettings:
        provider, model = (settings.provider or "").strip(), (settings.model or "").strip()
        guidance = settings.guidance.strip()
        if len(guidance) > MAX_GUIDANCE_CHARS:
            raise InvalidGraphSettingsError(f"The guidance can be at most {MAX_GUIDANCE_CHARS} characters.")
        if settings.enabled:
            if kb.settings.external is not None:
                raise InvalidGraphSettingsError("An external knowledge base has no documents to build a graph from.")
            if not kb.settings.embedding.provider or not kb.settings.embedding.model:
                raise InvalidGraphSettingsError("Choose an embedding model for this knowledge base first.")
            if not provider or not model:
                raise InvalidGraphSettingsError("Choose the model that reads the documents.")
            if provider not in self.models.configured_providers(caller.workspace_id):
                raise InvalidGraphSettingsError(f"Save the {provider} credentials before using it here.")
            self.models.require_model(caller.workspace_id, provider, model)
        return GraphSettings(settings.enabled, provider or None, model or None, guidance)

    # ---------- building ----------

    def document_indexed(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> None:
        """Called when a document was indexed; queues a build when the knowledge base has a graph."""
        if self.store.settings(workspace_id, kb_id).enabled:
            self.queue.enqueue(workspace_id, kb_id)

    def sync_next(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> SyncOutcome:
        if self.store.next_job(workspace_id, kb_id) is None:
            return SyncOutcome.DONE
        with self.lock.hold() as held:
            if not held:
                return SyncOutcome.BUSY
            job = self.store.next_job(workspace_id, kb_id)
            if job is None:
                return SyncOutcome.DONE
            if isinstance(job, ClearJob):
                self.engine.clear(job.knowledge_base_id)
                self.store.forget_all(job.workspace_id, job.knowledge_base_id)
                return SyncOutcome.DONE
            if isinstance(job, RemoveJob):
                self.engine.remove(job.space, job.document_id)
                self.store.forget(workspace_id, kb_id, job.document_id)
                return SyncOutcome.MORE
            self._build(job)
            return SyncOutcome.MORE

    def _build(self, job: BuildJob) -> None:
        self.store.begin(job)
        try:
            self.engine.clear(job.space.knowledge_base_id, keep=job.space.name)
            usage = self.engine.build(job, lambda: self.store.wants(job))
        except GraphEngineError as error:
            if self.store.wants(job):
                self.store.fail(job, error.message)
            else:
                self.store.postpone(job)
        except Exception:
            # One bad document must not stop the others; the log keeps the cause.
            logger.exception("building the graph of document %s failed", job.document_id)
            self.store.fail(job, UNEXPECTED_FAILURE)
        else:
            self.store.finish(job, usage)

    # ---------- searching ----------

    def search(self, scope: SearchScope, kb: KnowledgeBaseRecord, query: str, limit: int) -> GraphContext:
        """Relations about the question and up to `limit` passages that state them.

        Only relations with a passage among those are returned, so everything the model reads can be cited. The
        engine merges what all documents say about a relation into one description, so a relation is left out as
        soon as one of its passages may not be read; the passages that may are still added.
        Empty when the knowledge base has no graph. Raises `GraphEngineError`.
        """
        embedding = kb.settings.embedding
        if kb.settings.external is not None or kb.embedding_dimension is None or not embedding.provider:
            return GraphContext()
        settings = self.store.settings(scope.workspace_id, kb.id)
        if not settings.enabled:
            return GraphContext()
        space = GraphSpace(scope.workspace_id, kb.id, embedding, kb.embedding_dimension, settings)
        found = self.engine.search(space, query, RELATION_CANDIDATES).relations
        refs = list(dict.fromkeys(ref for relation in found for ref in relation.passages))
        live = self.store.live_passages(scope, refs) if refs else {}
        chosen: dict[PassageRef, RetrievedChunk] = {}
        relations: list[KnowledgeRelation] = []
        for relation in found:
            stated_in = [ref for ref in relation.passages if ref in live]
            if not any(ref in chosen for ref in stated_in) and stated_in and len(chosen) < limit:
                chosen[stated_in[0]] = _chunk(kb.id, live[stated_in[0]])
            segments = _segments(stated_in, chosen)
            if segments and len(stated_in) == len(relation.passages):
                relations.append(KnowledgeRelation(relation.source, relation.target, relation.description, segments))
            if len(relations) == MAX_RELATIONS:
                break
        return GraphContext(tuple(relations), tuple(chosen.values()))


def _segments(refs: list[PassageRef], chosen: dict[PassageRef, RetrievedChunk]) -> tuple[SegmentId, ...]:
    found = (chosen[ref].segment_id for ref in refs if ref in chosen)
    return tuple(segment_id for segment_id in found if segment_id is not None)


def _chunk(kb_id: KnowledgeBaseId, passage: LivePassage) -> RetrievedChunk:
    return RetrievedChunk(
        knowledge_base_id=kb_id,
        document_id=passage.document_id,
        document_name=passage.document_name,
        segment_id=passage.segment_id,
        content=passage.content,
        position=passage.position,
        page=passage.page,
        heading=passage.heading,
        score=0.0,
        vector_score=None,
        keyword_score=None,
        from_graph=True,
    )
