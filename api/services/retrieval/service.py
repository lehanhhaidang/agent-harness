"""Search one knowledge base for a question.

Flow (sources: the vector, full-text, and weighted hybrid flow of an established platform's
retrieval service; see `domain.retrieval.scoring`):

1. The question is normalized and tokenized exactly like documents (EN/VI stopwords are dropped from
   the query when non-stopwords remain).
2. Vector search and keyword search over-fetch `max(top_k × 5, 50)` (capped at 200) candidates; hybrid
   takes the union.
3. Every candidate is scored on one scale: vector cosine, TF-IDF cosine over the candidates,
   reciprocal rank fusion (RRF, k=60), or the weighted sum of both. The score threshold applies only
   after this (and after reranking), never inside one search branch.
4. When reranking is enabled, the top candidate pool is reranked before thresholding and slicing to
   `top_k`. Multi-base calls rerank once over the merged child pool.
5. Parent-child bases return each matched child's parent, scored by its best child, expanded only
   after scoring, reranking, and slicing to `top_k`. `top_k` counts children, as established platforms
   do, so a long parent cannot multiply the context.

Without a usable query vector (no embedding model, no vectors stored yet, or the provider
failing) the search falls back to keywords and says so in the result.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from domain.ingestion.headings import with_heading
from domain.ingestion.text import normalize_text
from domain.ingestion.tokens import query_tokens, tokenize
from domain.knowledge.properties import (
    InvalidPropertyError,
    PropertyCondition,
    PropertyField,
    check_conditions,
    describe_fields,
    resolve_today,
)
from domain.retrieval.scoring import keyword_scores, rrf_score, weighted_score
from enums.knowledge import ChunkMode, FusionMode, PropertyType, RetrievalMethod, SearchMode
from libs.caller import AdminCaller, AppId, WorkspaceId
from libs.clock import utcnow
from services.embeddings.contracts import EmbeddingError, EmbeddingUnavailableError
from services.external_knowledge.contracts import ExternalApiNotFoundError, ExternalCallError, ExternalQuery
from services.knowledge.contracts import (
    AppKnowledge,
    ExternalSource,
    InvalidKnowledgeSettingsError,
    KnowledgeBaseId,
    KnowledgeBaseNotFoundError,
    KnowledgeBaseRecord,
    RetrievalSettings,
    SegmentId,
)
from services.knowledge.validation import check_retrieval
from services.retrieval.contracts import (
    MAX_QUERY_CHARS,
    AppKnowledgeSource,
    AppRetrievalPolicy,
    AppRetrievalResult,
    Candidate,
    ContextWindow,
    DocumentContextRequest,
    ExternalSearch,
    FilterableField,
    GraphSearch,
    GraphSearchError,
    KnowledgeBases,
    KnowledgeBaseSummary,
    KnowledgeRelation,
    MatchedChild,
    MultiRetrievalRequest,
    QueryEmbedder,
    Requester,
    Reranker,
    RerankError,
    RerankRequest,
    RetrievalResult,
    RetrievalWarning,
    RetrievedChunk,
    SearchIndex,
    SearchScope,
)

logger = logging.getLogger(__name__)

OVERFETCH_MULTIPLIER = 5
MIN_FETCH_LIMIT = 50
MAX_FETCH_LIMIT = 200
RERANK_POOL_MULTIPLIER = 3
MIN_RERANK_POOL = 30
MAX_RERANK_CANDIDATES = 50
MAX_CONTEXT_NEIGHBORS = 5
MAX_CONTEXT_READ_CHARS = 12_000
LISTED_VALUES_MAX = 20
"""Values in use the model is told per text property."""


@dataclass(frozen=True, slots=True)
class _Request:
    workspace_id: WorkspaceId
    requester: Requester
    query: str
    settings: RetrievalSettings
    rerank: bool = True
    """False when `retrieve_many` will rerank the merged pool once across bases."""
    expand_parents: bool = True
    """False when `retrieve_many` will expand parents after cross-base reranking and slicing."""
    conditions: tuple[PropertyCondition, ...] = ()
    """Checked against the fields of the base being searched."""


@dataclass(frozen=True, slots=True)
class RetrievalService:
    """Invariant: every search is scoped to the workspace and the knowledge base (see `SearchIndex`), and every
    search or read for an app applies the conditions its admin set on document properties."""

    knowledge_bases: KnowledgeBases
    apps: AppKnowledgeSource
    index: SearchIndex
    embedder: QueryEmbedder
    external: ExternalSearch
    reranker: Reranker | None = None
    clock: Callable[[], datetime] = utcnow
    """Decides what `today` means in conditions: the date in UTC."""
    graph: GraphSearch | None = None

    def test(
        self,
        caller: AdminCaller,
        kb_id: KnowledgeBaseId,
        query: str,
        settings: RetrievalSettings | None = None,
        filters: Sequence[PropertyCondition] = (),
    ) -> RetrievalResult:
        """Retrieval as an end user would get it, for an admin trying out a base.

        Any admin of the workspace may test with arbitrary `RetrievalSettings` without mutating the
        base. Raises `KnowledgeBaseNotFoundError` or `InvalidKnowledgeSettingsError`.
        """
        checked = check_retrieval(settings or RetrievalSettings())
        kb = self.knowledge_bases.get_knowledge_base(caller.workspace_id, kb_id)
        try:
            conditions = check_conditions(kb.property_fields, filters)
        except InvalidPropertyError as error:
            raise InvalidKnowledgeSettingsError(error.message) from error
        request = _Request(caller.workspace_id, Requester(), query, checked, conditions=conditions)
        return self._with_graph(self._search(kb, request), [(kb, conditions)], request)

    def retrieve(
        self,
        workspace_id: WorkspaceId,
        kb_id: KnowledgeBaseId,
        requester: Requester,
        query: str,
        settings: RetrievalSettings | None = None,
    ) -> RetrievalResult:
        """Chunks of `kb_id`, best first, searched with the caller's `RetrievalSettings`.

        Raises `KnowledgeBaseNotFoundError`. An empty question finds nothing.
        """
        kb = self.knowledge_bases.get_knowledge_base(workspace_id, kb_id)
        request = _Request(workspace_id, requester, query, settings or RetrievalSettings())
        return self._with_graph(self._search(kb, request), [(kb, ())], request)

    def retrieve_many(self, request: MultiRetrievalRequest) -> RetrievalResult:
        """Chunks across `request.knowledge_base_ids`, merged and optionally reranked once.

        Raises `KnowledgeBaseNotFoundError` unless `request.skip_missing` is True.
        """
        settings = request.settings
        if not request.knowledge_base_ids:
            return RetrievalResult(chunks=(), method=settings.method)
        will_rerank = (
            settings.rerank_enabled
            and self.reranker is not None
            and bool(settings.rerank_provider)
            and bool(settings.rerank_model)
        )
        per_kb_top_k = min(MAX_RERANK_CANDIDATES, max(settings.top_k * 2, 20)) if will_rerank else settings.top_k
        per_kb_settings = replace(settings, top_k=per_kb_top_k, score_threshold=None, rerank_enabled=False)
        sub_req = _Request(
            request.workspace_id,
            request.requester,
            request.query,
            per_kb_settings,
            rerank=False,
            expand_parents=False,
        )
        order = {kb_id: i for i, kb_id in enumerate(request.knowledge_base_ids)}
        chunks: list[RetrievedChunk] = []
        warnings: list[RetrievalWarning] = []
        parent_child_kbs: set[KnowledgeBaseId] = set()
        searched: list[tuple[KnowledgeBaseRecord, tuple[PropertyCondition, ...]]] = []
        for kb_id in request.knowledge_base_ids:
            try:
                kb = self.knowledge_bases.get_knowledge_base(request.workspace_id, kb_id)
            except KnowledgeBaseNotFoundError:
                if request.skip_missing:
                    continue
                raise
            conditions = tuple(request.filters.get(kb_id, ()))
            searched.append((kb, conditions))
            if kb.settings.external is None and kb.settings.chunking.mode is ChunkMode.PARENT_CHILD:
                parent_child_kbs.add(kb.id)
            result = self._search(kb, replace(sub_req, conditions=conditions))
            chunks.extend(result.chunks)
            warnings.extend(result.warnings)
        chunks.sort(key=lambda c: (-c.score, order[c.knowledge_base_id], str(c.document_id), c.position))
        if will_rerank and chunks:
            text = normalize_text(request.query)[:MAX_QUERY_CHARS]
            rerank_req = RerankRequest(
                workspace_id=request.workspace_id,
                provider=settings.rerank_provider or "",
                model=settings.rerank_model or "",
                query=text,
                chunks=chunks[:MAX_RERANK_CANDIDATES],
                top_n=settings.top_k,
            )
            chunks, rerank_warning = self._rerank(rerank_req)
            if rerank_warning is not None:
                warnings.append(rerank_warning)
        if settings.score_threshold is not None:
            chunks = [c for c in chunks if c.score >= settings.score_threshold]
        chunks = chunks[: settings.top_k]
        if parent_child_kbs and chunks:
            chunks = self._expand_parents_many(request.workspace_id, parent_child_kbs, chunks, order)
        result = RetrievalResult(
            chunks=tuple(chunks),
            method=settings.method,
            warnings=tuple(dict.fromkeys(warnings)),
        )
        return self._with_graph(result, searched, replace(sub_req, settings=settings))

    def retrieval_policy(self, workspace_id: WorkspaceId, app_id: AppId) -> AppRetrievalPolicy:
        """How chat should retrieve for `app_id` before calling the model."""
        knowledge = self.apps.get_app_knowledge(workspace_id, app_id)
        settings = knowledge.retrieval
        return AppRetrievalPolicy(
            has_knowledge=bool(knowledge.knowledge_base_ids),
            retrieval_mode=settings.retrieval_mode,
            query_rewrite_enabled=settings.query_rewrite_enabled,
            show_sources=settings.show_sources,
        )

    def retrieve_for_app(
        self,
        workspace_id: WorkspaceId,
        app_id: AppId,
        requester: Requester,
        query: str,
        filters: Sequence[PropertyCondition] = (),
    ) -> AppRetrievalResult:
        """Chunks from every knowledge base of the app, searched and merged with the app's settings.

        `filters` come from the model and only narrow the search: they are added to the admin's conditions.
        Raises `AppNotFoundError`, or `InvalidPropertyError` when `filters` fit none of the app's bases.
        """
        knowledge = self.apps.get_app_knowledge(workspace_id, app_id)
        settings = knowledge.retrieval
        if not knowledge.knowledge_base_ids:
            return AppRetrievalResult(show_sources=settings.show_sources)
        by_base = knowledge.filters if not filters else self._narrowed(workspace_id, knowledge, filters)
        result = self.retrieve_many(
            MultiRetrievalRequest(
                workspace_id=workspace_id,
                knowledge_base_ids=knowledge.knowledge_base_ids if not filters else tuple(by_base),
                requester=requester,
                query=query,
                settings=RetrievalSettings(
                    method=settings.method,
                    fusion_mode=settings.fusion_mode,
                    vector_weight=settings.vector_weight,
                    top_k=settings.top_k,
                    score_threshold=settings.score_threshold,
                    rerank_enabled=settings.rerank_enabled,
                    rerank_provider=settings.rerank_provider,
                    rerank_model=settings.rerank_model,
                ),
                skip_missing=True,
                filters=by_base,
            )
        )
        return AppRetrievalResult(
            chunks=result.chunks,
            warnings=result.warnings,
            show_sources=settings.show_sources,
            searched=True,
            relations=result.relations,
        )

    def _narrowed(
        self, workspace_id: WorkspaceId, knowledge: AppKnowledge, filters: Sequence[PropertyCondition]
    ) -> dict[KnowledgeBaseId, tuple[PropertyCondition, ...]]:
        """The bases still worth searching, in the app's order, with the admin's conditions plus `filters`.

        A base without a field has no document with a value for it, so it stays only when every condition on a
        field it lacks accepts that; an external base has no properties at all. Raises `InvalidPropertyError`
        when a field exists in no base or a condition fits none that has it.
        """
        bases = self._bases(workspace_id, knowledge)
        fields = _all_fields(bases)
        for condition in filters:
            _check_somewhere(bases, fields, condition)
        narrowed: dict[KnowledgeBaseId, tuple[PropertyCondition, ...]] = {}
        for kb in bases:
            names = {f.name for f in kb.property_fields}
            known = [c for c in filters if c.field in names]
            if not all(c.accepts_no_value for c in filters if c.field not in names):
                continue
            try:
                added = check_conditions(kb.property_fields, known)
            except InvalidPropertyError:
                continue  # The same name with another type here; the condition fits another base.
            narrowed[kb.id] = (*knowledge.filters.get(kb.id, ()), *added)
        return narrowed

    def _bases(self, workspace_id: WorkspaceId, knowledge: AppKnowledge) -> list[KnowledgeBaseRecord]:
        """The app's bases in its order, without those deleted after the app settings were read."""
        found = []
        for kb_id in dict.fromkeys(knowledge.knowledge_base_ids):
            try:
                found.append(self.knowledge_bases.get_knowledge_base(workspace_id, kb_id))
            except KnowledgeBaseNotFoundError:
                continue
        return found

    def filterable_fields(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[PropertyField, ...]:
        """Every property field of the app's bases, each name once. Raises `AppNotFoundError`."""
        return _all_fields(self._bases(workspace_id, self.apps.get_app_knowledge(workspace_id, app_id)))

    def readable_knowledge_bases(
        self,
        workspace_id: WorkspaceId,
        app_id: AppId,
        requester: Requester,  # noqa: ARG002 - who asks matters again with the Access module (spec AC-01)
    ) -> list[KnowledgeBaseSummary]:
        """The app's knowledge bases, in the app's order.

        An app without bases gives an empty list. A base deleted after the app settings were read is
        left out. Raises `AppNotFoundError`.
        """
        knowledge = self.apps.get_app_knowledge(workspace_id, app_id)
        return [
            KnowledgeBaseSummary(
                kb.id,
                kb.settings.name,
                kb.settings.description,
                self._fields_in_use(workspace_id, kb, knowledge.filters.get(kb.id, ())),
            )
            for kb in self._bases(workspace_id, knowledge)
        ]

    def _fields_in_use(
        self, workspace_id: WorkspaceId, kb: KnowledgeBaseRecord, conditions: tuple[PropertyCondition, ...]
    ) -> tuple[FilterableField, ...]:
        """The base's fields with values of documents that pass the admin's conditions, so no other value is told."""
        texts = [f.name for f in kb.property_fields if f.type is PropertyType.TEXT]
        used: dict[str, list[str]] = {}
        if texts:
            scope = SearchScope(workspace_id, kb.id, self._resolved(kb, conditions))
            used = self.index.values_in_use(scope, texts, LISTED_VALUES_MAX + 1)
        return tuple(
            FilterableField(
                f, tuple(used.get(f.name, ())[:LISTED_VALUES_MAX]), len(used.get(f.name, ())) > LISTED_VALUES_MAX
            )
            for f in kb.property_fields
        )

    def _resolved(
        self, kb: KnowledgeBaseRecord, conditions: tuple[PropertyCondition, ...]
    ) -> tuple[PropertyCondition, ...]:
        return resolve_today(kb.property_fields, conditions, self.clock().date()) if conditions else ()

    def read_document_context(self, request: DocumentContextRequest) -> list[RetrievedChunk]:
        """Read neighboring top-level segments around `request.position` within the app's readable bases."""
        knowledge = self.apps.get_app_knowledge(request.workspace_id, request.app_id)
        if not knowledge.knowledge_base_ids:
            return []
        # A condition on a base deleted meanwhile needs no date: its documents are gone too.
        filters = {
            kb.id: self._resolved(kb, knowledge.filters[kb.id])
            for kb in (self._bases(request.workspace_id, knowledge) if knowledge.filters else ())
            if kb.id in knowledge.filters
        }
        before = min(max(0, request.before), MAX_CONTEXT_NEIGHBORS)
        after = min(max(0, request.after), MAX_CONTEXT_NEIGHBORS)
        window = ContextWindow(
            workspace_id=request.workspace_id,
            knowledge_base_ids=knowledge.knowledge_base_ids,
            document_id=request.document_id,
            position=max(1, request.position),
            before=before,
            after=after,
            filters=filters,
        )
        chunks = self.index.read_context(window)
        return _cap_context_chars(chunks, MAX_CONTEXT_READ_CHARS)

    def _with_graph(
        self,
        result: RetrievalResult,
        searched: Sequence[tuple[KnowledgeBaseRecord, tuple[PropertyCondition, ...]]],
        request: "_Request",
    ) -> RetrievalResult:
        """Add what the bases' knowledge graphs know: relations, and the passages that state them.

        `searched` pairs each base with its conditions, which hold for the graph as for the search."""
        text = normalize_text(request.query)[:MAX_QUERY_CHARS]
        if self.graph is None or not text:
            return result
        room = request.settings.top_k
        chunks = {c.segment_id: c for c in result.chunks if c.segment_id is not None}
        added: list[RetrievedChunk] = []
        relations: list[KnowledgeRelation] = []
        warnings = list(result.warnings)
        for kb, conditions in searched:
            scope = SearchScope(request.workspace_id, kb.id, self._resolved(kb, conditions))
            try:
                context = self.graph.search(scope, kb, text, room)
            except GraphSearchError as error:
                logger.warning("graph search failed for knowledge base %s: %s", kb.id, error)
                warnings.append(RetrievalWarning.GRAPH_FAILED)
                continue
            for chunk in context.chunks:
                if chunk.segment_id is not None and chunk.segment_id not in chunks and len(added) < room:
                    chunks[chunk.segment_id] = chunk
                    added.append(chunk)
            relations.extend(r for r in context.relations if any(s in chunks for s in r.segment_ids))
        return replace(
            result,
            chunks=(*result.chunks, *added),
            warnings=tuple(dict.fromkeys(warnings)),
            relations=tuple(relations),
        )

    def _search(self, kb: KnowledgeBaseRecord, request: "_Request") -> RetrievalResult:
        settings = request.settings
        method = settings.method if kb.search_mode is SearchMode.HYBRID else RetrievalMethod.FULL_TEXT
        text = normalize_text(request.query)[:MAX_QUERY_CHARS]
        if not text:
            return RetrievalResult(chunks=(), method=method)
        scope = SearchScope(request.workspace_id, kb.id, self._resolved(kb, request.conditions))
        if kb.settings.external is not None:
            return self._search_external(kb, kb.settings.external, request, text)

        warnings: list[RetrievalWarning] = []
        vector: Sequence[float] | None = None
        if method is not RetrievalMethod.FULL_TEXT:
            vector, warning = self._query_vector(request.workspace_id, kb, text)
            if vector is None:
                method = RetrievalMethod.FULL_TEXT
                warnings.append(warning or RetrievalWarning.QUERY_EMBEDDING_FAILED)

        tokens = query_tokens(text)
        if method is not RetrievalMethod.VECTOR and not tokens:
            warnings.append(RetrievalWarning.NO_KEYWORDS)
        fetch_limit = min(MAX_FETCH_LIMIT, max(settings.top_k * OVERFETCH_MULTIPLIER, MIN_FETCH_LIMIT))
        pool = self._candidates(scope, method, vector, tokens, fetch_limit)
        chunks = _scored(kb.id, pool, tokens, method, settings)
        if (
            request.rerank
            and settings.rerank_enabled
            and self.reranker is not None
            and settings.rerank_provider
            and settings.rerank_model
            and chunks
        ):
            pool_size = min(MAX_RERANK_CANDIDATES, max(settings.top_k * RERANK_POOL_MULTIPLIER, MIN_RERANK_POOL))
            chunks, rerank_warning = self._rerank(
                RerankRequest(
                    workspace_id=request.workspace_id,
                    provider=settings.rerank_provider,
                    model=settings.rerank_model,
                    query=text,
                    chunks=chunks[:pool_size],
                    top_n=settings.top_k,
                )
            )
            if rerank_warning is not None:
                warnings.append(rerank_warning)
        if settings.score_threshold is not None:
            chunks = [c for c in chunks if c.score >= settings.score_threshold]
        chunks = chunks[: settings.top_k]
        if request.expand_parents and kb.settings.chunking.mode is ChunkMode.PARENT_CHILD:
            chunks = self._parents(scope, chunks)
        return RetrievalResult(chunks=tuple(chunks), method=method, warnings=tuple(warnings))

    def _search_external(
        self, kb: KnowledgeBaseRecord, source: ExternalSource, request: "_Request", text: str
    ) -> RetrievalResult:
        """Ask the external service."""
        settings = request.settings
        query = ExternalQuery(
            knowledge_id=source.knowledge_id,
            query=text,
            top_k=settings.top_k,
            score_threshold=settings.score_threshold or 0.0,
        )
        try:
            records = self.external.search(request.workspace_id, source, query, request.requester)
        except (ExternalCallError, ExternalApiNotFoundError):
            return RetrievalResult(chunks=(), method=None, warnings=(RetrievalWarning.EXTERNAL_FAILED,))
        chunks = [
            RetrievedChunk(
                knowledge_base_id=kb.id,
                document_id=None,
                document_name=record.title or "",
                segment_id=None,
                content=record.content,
                position=position,
                page=None,
                score=record.score,
                vector_score=None,
                keyword_score=None,
            )
            for position, record in enumerate(records)
            if settings.score_threshold is None or record.score >= settings.score_threshold
        ]
        chunks.sort(key=lambda c: (-c.score, c.position))
        return RetrievalResult(chunks=tuple(chunks[: settings.top_k]), method=None)

    def _candidates(
        self,
        scope: SearchScope,
        method: RetrievalMethod,
        vector: Sequence[float] | None,
        tokens: Sequence[str],
        limit: int,
    ) -> "_CandidatePool":
        """Union of vector and keyword candidates with their 1-based rank in each branch."""
        found: dict[SegmentId, Candidate] = {}
        vector_ranks: dict[SegmentId, int] = {}
        keyword_ranks: dict[SegmentId, int] = {}
        if vector is not None:
            for rank, candidate in enumerate(self.index.vector_search(scope, vector, limit), start=1):
                vector_ranks.setdefault(candidate.segment_id, rank)
                found.setdefault(candidate.segment_id, candidate)
        if method is not RetrievalMethod.VECTOR and tokens:
            for rank, candidate in enumerate(self.index.keyword_search(scope, tokens, vector, limit), start=1):
                keyword_ranks.setdefault(candidate.segment_id, rank)
                found.setdefault(candidate.segment_id, candidate)
        return _CandidatePool(list(found.values()), vector_ranks, keyword_ranks)

    def _rerank(self, request: RerankRequest) -> tuple[list[RetrievedChunk], RetrievalWarning | None]:
        assert self.reranker is not None
        try:
            return self.reranker.rerank(request), None
        except RerankError as error:
            logger.warning("Rerank failed for provider=%s model=%s: %s", request.provider, request.model, error.message)
            return list(request.chunks), RetrievalWarning.RERANK_FAILED

    def _query_vector(
        self, workspace_id: WorkspaceId, kb: KnowledgeBaseRecord, text: str
    ) -> tuple[Sequence[float] | None, RetrievalWarning | None]:
        provider, model = kb.settings.embedding.provider, kb.settings.embedding.model
        if kb.embedding_dimension is None or not provider or not model:
            return None, RetrievalWarning.NO_VECTORS
        try:
            vectors = self.embedder.embed_query(workspace_id, provider, model, text)
        except (EmbeddingUnavailableError, EmbeddingError):
            return None, RetrievalWarning.QUERY_EMBEDDING_FAILED
        return vectors.vectors[0], None

    def _parents(self, scope: SearchScope, children: list[RetrievedChunk]) -> list[RetrievedChunk]:
        """Replace children by their parents, in order of each parent's best child."""
        groups: dict[SegmentId, list[RetrievedChunk]] = {}
        for child in children:
            key = child.segment_id if child.parent_id is None else child.parent_id
            if key is not None:  # local chunks always have a segment
                groups.setdefault(key, []).append(child)
        parents = {p.segment_id: p for p in self.index.parents(scope, [k for k, v in groups.items() if v[0].parent_id])}
        result = []
        for key, members in groups.items():
            best = members[0]
            parent = parents.get(key)
            if best.parent_id is None:
                result.append(best)
            elif parent is not None:
                result.append(
                    replace(
                        best,
                        segment_id=parent.segment_id,
                        content=parent.content,
                        position=parent.position,
                        page=parent.page,
                        parent_id=None,
                        heading=parent.heading,
                        children=tuple(
                            MatchedChild(m.segment_id, m.content, m.score, m.heading)
                            for m in members
                            if m.segment_id is not None
                        ),
                    )
                )
        return result

    def _expand_parents_many(
        self,
        workspace_id: WorkspaceId,
        parent_child_kbs: set[KnowledgeBaseId],
        chunks: list[RetrievedChunk],
        order: dict[KnowledgeBaseId, int],
    ) -> list[RetrievedChunk]:
        """Expand surviving children of parent-child bases after cross-base reranking and slicing."""
        expanded: list[RetrievedChunk] = []
        by_kb: dict[KnowledgeBaseId, list[RetrievedChunk]] = {}
        for chunk in chunks:
            if chunk.knowledge_base_id in parent_child_kbs:
                by_kb.setdefault(chunk.knowledge_base_id, []).append(chunk)
            else:
                expanded.append(chunk)
        for kb_id, members in by_kb.items():
            expanded.extend(self._parents(SearchScope(workspace_id=workspace_id, knowledge_base_id=kb_id), members))
        expanded.sort(key=lambda c: (-c.score, order[c.knowledge_base_id], str(c.document_id), c.position))
        return expanded


def _all_fields(bases: Sequence[KnowledgeBaseRecord]) -> tuple[PropertyField, ...]:
    """The bases' fields, each name once; where types differ, the first base's."""
    fields: dict[str, PropertyField] = {}
    for kb in bases:
        for field in kb.property_fields:
            fields.setdefault(field.name, field)
    return tuple(fields.values())


def _check_somewhere(
    bases: Sequence[KnowledgeBaseRecord], fields: Sequence[PropertyField], condition: PropertyCondition
) -> None:
    """Raises `InvalidPropertyError`, listing the fields, unless `condition` fits at least one base."""
    problem = InvalidPropertyError(f'There is no field "{condition.field}". {describe_fields(fields)}')
    for kb in bases:
        if all(f.name != condition.field for f in kb.property_fields):
            continue
        try:
            check_conditions(kb.property_fields, [condition])
        except InvalidPropertyError as error:
            problem = InvalidPropertyError(f"{error.message} {describe_fields(fields)}")
        else:
            return
    raise problem


@dataclass(frozen=True, slots=True)
class _CandidatePool:
    candidates: list[Candidate]
    vector_ranks: dict[SegmentId, int]
    keyword_ranks: dict[SegmentId, int]


def _scored(
    kb_id: KnowledgeBaseId,
    pool: _CandidatePool,
    tokens: Sequence[str],
    method: RetrievalMethod,
    retrieval: RetrievalSettings,
) -> list[RetrievedChunk]:
    candidates = pool.candidates
    keywords: list[float | None] = [None] * len(candidates)
    if method is not RetrievalMethod.VECTOR:
        keywords = list(keyword_scores(tokens, [tokenize(with_heading(c.heading, c.content)) for c in candidates]))
    chunks = []
    for candidate, keyword in zip(candidates, keywords, strict=True):
        vector = candidate.vector_score if method is not RetrievalMethod.FULL_TEXT else None
        if method is RetrievalMethod.HYBRID:
            if retrieval.fusion_mode is FusionMode.RRF:
                score = rrf_score(
                    pool.vector_ranks.get(candidate.segment_id),
                    pool.keyword_ranks.get(candidate.segment_id),
                    retrieval.vector_weight,
                )
            else:
                score = weighted_score(vector or 0.0, keyword or 0.0, retrieval.vector_weight)
        else:
            score = (vector if method is RetrievalMethod.VECTOR else keyword) or 0.0
        chunks.append(_chunk(kb_id, candidate, score, vector, keyword))
    chunks.sort(key=lambda c: (-c.score, str(c.document_id), c.position))
    return chunks


def _chunk(
    kb_id: KnowledgeBaseId, candidate: Candidate, score: float, vector: float | None, keyword: float | None
) -> RetrievedChunk:
    return RetrievedChunk(
        knowledge_base_id=kb_id,
        document_id=candidate.document_id,
        document_name=candidate.document_name,
        segment_id=candidate.segment_id,
        content=candidate.content,
        position=candidate.position,
        page=candidate.page,
        score=score,
        vector_score=vector,
        keyword_score=keyword,
        parent_id=candidate.parent_id,
        heading=candidate.heading,
    )


def _cap_context_chars(chunks: list[RetrievedChunk], max_chars: int) -> list[RetrievedChunk]:
    kept: list[RetrievedChunk] = []
    total = 0
    for chunk in chunks:
        if kept and total + len(chunk.content) > max_chars:
            break
        kept.append(chunk)
        total += len(chunk.content)
    return kept
