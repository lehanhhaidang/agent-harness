"""Search one knowledge base for a question.

Flow (sources: the vector, full-text, and weighted hybrid flow of an established platform's
retrieval service; see `domain.retrieval.scoring`):

1. The question is normalized and tokenized exactly like documents.
2. Vector search and keyword search each take `top_k` candidates; hybrid takes the union.
3. Every candidate is scored on one scale: vector cosine, TF-IDF cosine over the candidates,
   or the weighted sum of both. The score threshold applies only after this, never inside
   one search method (thresholding vector hits early drops chunks that keywords would lift).
4. The best `top_k` remain; a rerank model may reorder them.
5. Parent-child bases return each matched child's parent, scored by its best child. `top_k`
   counts children, as established platforms do, so a long parent cannot multiply the context.

Without a usable query vector (no embedding model, no vectors stored yet, or the provider
failing) the search falls back to keywords and says so in the result.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from domain.ingestion.text import normalize_text
from domain.ingestion.tokens import tokenize
from domain.retrieval.scoring import keyword_scores, weighted_score
from enums.knowledge import ChunkMode, RetrievalMethod, SearchMode
from libs.caller import AdminCaller, AppId, RoleId, WorkspaceId
from services.embeddings.contracts import EmbeddingError, EmbeddingUnavailableError
from services.external_knowledge.contracts import ExternalApiNotFoundError, ExternalCallError, ExternalQuery
from services.knowledge.contracts import (
    ExternalSource,
    KnowledgeBaseId,
    KnowledgeBaseNotFoundError,
    KnowledgeBaseRecord,
    SegmentId,
)
from services.retrieval.contracts import (
    MAX_QUERY_CHARS,
    AppKnowledgeSource,
    AppRetrievalResult,
    Candidate,
    ExternalSearch,
    KnowledgeBases,
    KnowledgeBaseSummary,
    MatchedChild,
    QueryEmbedder,
    Requester,
    Reranker,
    RetrievalResult,
    RetrievalWarning,
    RetrievedChunk,
    SearchIndex,
    SearchScope,
)


@dataclass(frozen=True, slots=True)
class _Request:
    workspace_id: WorkspaceId
    requester: Requester
    query: str
    top_k: int
    score_threshold: float | None
    """None: no threshold (an app applies its own after merging)."""


@dataclass(frozen=True, slots=True)
class RetrievalService:
    """Invariant: every search is scoped to the workspace and pre-filtered by the given role IDs
    (see `SearchIndex`); no role IDs find nothing."""

    knowledge_bases: KnowledgeBases
    apps: AppKnowledgeSource
    index: SearchIndex
    embedder: QueryEmbedder
    external: ExternalSearch
    reranker: Reranker | None = None

    def test(
        self, caller: AdminCaller, kb_id: KnowledgeBaseId, role_ids: Sequence[RoleId], query: str
    ) -> RetrievalResult:
        """Retrieval as an end user with `role_ids` would get it, for an admin trying out a base.

        Any admin of the workspace may test. Raises `KnowledgeBaseNotFoundError`. A role from
        another workspace, or one without access, finds nothing.
        """
        return self.retrieve(caller.workspace_id, kb_id, Requester(role_ids=tuple(role_ids)), query)

    def retrieve(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, requester: Requester, query: str
    ) -> RetrievalResult:
        """Chunks of `kb_id` that one of the requester's roles may read, best first, cut by the base's own settings.

        Raises `KnowledgeBaseNotFoundError`. No roles, or an empty question, finds nothing.
        """
        kb = self.knowledge_bases.get_knowledge_base(workspace_id, kb_id)
        settings = kb.settings.retrieval
        return self._search(kb, _Request(workspace_id, requester, query, settings.top_k, settings.score_threshold))

    def retrieve_for_app(
        self, workspace_id: WorkspaceId, app_id: AppId, requester: Requester, query: str
    ) -> AppRetrievalResult:
        """Chunks from every knowledge base of the app that one of the requester's roles may read, best first.

        Each base searches with its own method and weights and returns up to the app's `top_k`;
        the merged list is cut by the app's threshold and `top_k` (sources: an established
        platform's retrieval across several knowledge bases). Scores are comparable because every
        method scores on 0..1; bases on different embedding models are not perfectly comparable,
        which an app-level rerank model will fix once one exists. Raises `AppNotFoundError`.
        """
        knowledge = self.apps.get_app_knowledge(workspace_id, app_id)
        settings = knowledge.retrieval
        if not knowledge.knowledge_base_ids:
            return AppRetrievalResult(show_sources=settings.show_sources)
        request = _Request(workspace_id, requester, query, settings.top_k, None)
        order = {kb_id: i for i, kb_id in enumerate(knowledge.knowledge_base_ids)}
        chunks: list[RetrievedChunk] = []
        warnings: list[RetrievalWarning] = []
        for kb_id in knowledge.knowledge_base_ids:
            try:
                kb = self.knowledge_bases.get_knowledge_base(workspace_id, kb_id)
            except KnowledgeBaseNotFoundError:
                continue  # deleted after the app settings were read
            result = self._search(kb, request)
            chunks.extend(result.chunks)
            warnings.extend(result.warnings)
        if settings.score_threshold is not None:
            chunks = [c for c in chunks if c.score >= settings.score_threshold]
        chunks.sort(key=lambda c: (-c.score, order[c.knowledge_base_id], str(c.document_id), c.position))
        return AppRetrievalResult(
            chunks=tuple(chunks[: settings.top_k]),
            warnings=tuple(dict.fromkeys(warnings)),
            show_sources=settings.show_sources,
            searched=True,
        )

    def readable_knowledge_bases(
        self, workspace_id: WorkspaceId, app_id: AppId, requester: Requester
    ) -> list[KnowledgeBaseSummary]:
        """The app's knowledge bases that one of the requester's roles may read, in the app's order.

        Read access is checked as a search checks it (`SearchIndex.can_read`), so a base the
        requester may not read is never returned and its name never reaches the model (spec P3-02,
        item 10). No roles, or an app without bases, gives an empty list. A base deleted after the
        app settings were read is left out. Raises `AppNotFoundError`.
        """
        knowledge = self.apps.get_app_knowledge(workspace_id, app_id)
        role_ids = tuple(dict.fromkeys(requester.role_ids))
        if not role_ids:
            return []
        readable: list[KnowledgeBaseSummary] = []
        for kb_id in dict.fromkeys(knowledge.knowledge_base_ids):
            try:
                kb = self.knowledge_bases.get_knowledge_base(workspace_id, kb_id)
            except KnowledgeBaseNotFoundError:
                continue
            if self.index.can_read(SearchScope(workspace_id=workspace_id, knowledge_base_id=kb.id, role_ids=role_ids)):
                readable.append(KnowledgeBaseSummary(kb.id, kb.settings.name, kb.settings.description))
        return readable

    def _search(self, kb: KnowledgeBaseRecord, request: "_Request") -> RetrievalResult:
        settings = kb.settings.retrieval
        method = settings.method if kb.search_mode is SearchMode.HYBRID else RetrievalMethod.FULL_TEXT
        text = normalize_text(request.query)[:MAX_QUERY_CHARS]
        role_ids = tuple(dict.fromkeys(request.requester.role_ids))
        if not role_ids or not text:
            return RetrievalResult(chunks=(), method=method)
        scope = SearchScope(workspace_id=request.workspace_id, knowledge_base_id=kb.id, role_ids=role_ids)
        if kb.settings.external is not None:
            return self._search_external(kb, kb.settings.external, scope, request, text)

        warnings: list[RetrievalWarning] = []
        vector: Sequence[float] | None = None
        if method is not RetrievalMethod.FULL_TEXT:
            vector, warning = self._query_vector(request.workspace_id, kb, text)
            if vector is None:
                method = RetrievalMethod.FULL_TEXT
                warnings.append(warning or RetrievalWarning.QUERY_EMBEDDING_FAILED)

        tokens = tokenize(text)
        if method is not RetrievalMethod.VECTOR and not tokens:
            warnings.append(RetrievalWarning.NO_KEYWORDS)
        candidates = self._candidates(scope, method, vector, tokens, request.top_k)
        chunks = _best(kb, candidates, tokens, method, request)
        if settings.rerank_enabled and self.reranker is not None and chunks:
            chunks = self.reranker.rerank(text, chunks, request.top_k)
        if kb.settings.chunking.mode is ChunkMode.PARENT_CHILD:
            chunks = self._parents(scope, chunks)
        return RetrievalResult(chunks=tuple(chunks), method=method, warnings=tuple(warnings))

    def _search_external(
        self, kb: KnowledgeBaseRecord, source: ExternalSource, scope: SearchScope, request: "_Request", text: str
    ) -> RetrievalResult:
        """Ask the external service only when a role may read the base, so it never learns of other askers."""
        if not self.index.can_read(scope):
            return RetrievalResult(chunks=(), method=None)
        query = ExternalQuery(
            knowledge_id=source.knowledge_id,
            query=text,
            top_k=request.top_k,
            score_threshold=request.score_threshold or 0.0,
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
            if request.score_threshold is None or record.score >= request.score_threshold
        ]
        chunks.sort(key=lambda c: (-c.score, c.position))
        return RetrievalResult(chunks=tuple(chunks[: request.top_k]), method=None)

    def _candidates(
        self,
        scope: SearchScope,
        method: RetrievalMethod,
        vector: Sequence[float] | None,
        tokens: Sequence[str],
        limit: int,
    ) -> list[Candidate]:
        """Union of the vector and keyword candidates the method uses, without duplicates."""
        found: dict[SegmentId, Candidate] = {}
        if vector is not None:
            for candidate in self.index.vector_search(scope, vector, limit):
                found.setdefault(candidate.segment_id, candidate)
        if method is not RetrievalMethod.VECTOR and tokens:
            for candidate in self.index.keyword_search(scope, tokens, vector, limit):
                found.setdefault(candidate.segment_id, candidate)
        return list(found.values())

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
                        children=tuple(
                            MatchedChild(m.segment_id, m.content, m.score) for m in members if m.segment_id is not None
                        ),
                    )
                )
        return result


def _best(
    kb: KnowledgeBaseRecord,
    candidates: list[Candidate],
    query_tokens: Sequence[str],
    method: RetrievalMethod,
    request: "_Request",
) -> list[RetrievedChunk]:
    keywords: list[float | None] = [None] * len(candidates)
    if method is not RetrievalMethod.VECTOR:
        keywords = list(keyword_scores(query_tokens, [tokenize(c.content) for c in candidates]))
    chunks = []
    for candidate, keyword in zip(candidates, keywords, strict=True):
        vector = candidate.vector_score if method is not RetrievalMethod.FULL_TEXT else None
        if method is RetrievalMethod.HYBRID:
            score = weighted_score(vector or 0.0, keyword or 0.0, kb.settings.retrieval.vector_weight)
        else:
            score = (vector if method is RetrievalMethod.VECTOR else keyword) or 0.0
        if request.score_threshold is not None and score < request.score_threshold:
            continue
        chunks.append(_chunk(kb.id, candidate, score, vector, keyword))
    chunks.sort(key=lambda c: (-c.score, str(c.document_id), c.position))
    return chunks[: request.top_k]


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
    )
