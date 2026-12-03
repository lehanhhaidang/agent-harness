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
from libs.caller import AdminCaller, RoleId, WorkspaceId
from services.embeddings.contracts import EmbeddingError, EmbeddingUnavailableError
from services.knowledge.contracts import KnowledgeBaseId, KnowledgeBaseRecord, RetrievalSettings, SegmentId
from services.retrieval.contracts import (
    MAX_QUERY_CHARS,
    Candidate,
    KnowledgeBases,
    MatchedChild,
    QueryEmbedder,
    Reranker,
    RetrievalResult,
    RetrievalWarning,
    RetrievedChunk,
    SearchIndex,
    SearchScope,
)


@dataclass(frozen=True, slots=True)
class RetrievalService:
    knowledge_bases: KnowledgeBases
    index: SearchIndex
    embedder: QueryEmbedder
    reranker: Reranker | None = None

    def test(
        self, caller: AdminCaller, kb_id: KnowledgeBaseId, role_ids: Sequence[RoleId], query: str
    ) -> RetrievalResult:
        """Retrieval as an end user with `role_ids` would get it, for an admin trying out a base.

        Any admin of the workspace may test. Raises `KnowledgeBaseNotFoundError`. A role from
        another workspace, or one without access, finds nothing.
        """
        return self.retrieve(caller.workspace_id, kb_id, role_ids, query)

    def retrieve(
        self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, role_ids: Sequence[RoleId], query: str
    ) -> RetrievalResult:
        """Chunks of `kb_id` that one of `role_ids` may read, best first.

        Raises `KnowledgeBaseNotFoundError`. No roles, or an empty question, finds nothing.
        """
        kb = self.knowledge_bases.get_knowledge_base(workspace_id, kb_id)
        settings = kb.settings.retrieval
        method = settings.method if kb.search_mode is SearchMode.HYBRID else RetrievalMethod.FULL_TEXT
        text = normalize_text(query)[:MAX_QUERY_CHARS]
        if not role_ids or not text:
            return RetrievalResult(chunks=(), method=method)
        scope = SearchScope(workspace_id=workspace_id, knowledge_base_id=kb_id, role_ids=tuple(dict.fromkeys(role_ids)))

        warnings: list[RetrievalWarning] = []
        vector: Sequence[float] | None = None
        if method is not RetrievalMethod.FULL_TEXT:
            vector, warning = self._query_vector(workspace_id, kb, text)
            if vector is None:
                method = RetrievalMethod.FULL_TEXT
                warnings.append(warning or RetrievalWarning.QUERY_EMBEDDING_FAILED)

        tokens = tokenize(text)
        if method is not RetrievalMethod.VECTOR and not tokens:
            warnings.append(RetrievalWarning.NO_KEYWORDS)
        candidates = self._candidates(scope, method, vector, tokens, settings.top_k)
        chunks = _best(kb_id, candidates, tokens, method, settings)
        if settings.rerank_enabled and self.reranker is not None and chunks:
            chunks = self.reranker.rerank(text, chunks, settings.top_k)
        if kb.settings.chunking.mode is ChunkMode.PARENT_CHILD:
            chunks = self._parents(scope, chunks)
        return RetrievalResult(chunks=tuple(chunks), method=method, warnings=tuple(warnings))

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
            groups.setdefault(child.segment_id if child.parent_id is None else child.parent_id, []).append(child)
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
                        children=tuple(MatchedChild(m.segment_id, m.content, m.score) for m in members),
                    )
                )
        return result


def _best(
    kb_id: KnowledgeBaseId,
    candidates: list[Candidate],
    query_tokens: Sequence[str],
    method: RetrievalMethod,
    settings: RetrievalSettings,
) -> list[RetrievedChunk]:
    keywords: list[float | None] = [None] * len(candidates)
    if method is not RetrievalMethod.VECTOR:
        keywords = list(keyword_scores(query_tokens, [tokenize(c.content) for c in candidates]))
    chunks = []
    for candidate, keyword in zip(candidates, keywords, strict=True):
        vector = candidate.vector_score if method is not RetrievalMethod.FULL_TEXT else None
        if method is RetrievalMethod.HYBRID:
            score = weighted_score(vector or 0.0, keyword or 0.0, settings.vector_weight)
        else:
            score = (vector if method is RetrievalMethod.VECTOR else keyword) or 0.0
        if settings.score_threshold is not None and score < settings.score_threshold:
            continue
        chunks.append(_chunk(kb_id, candidate, score, vector, keyword))
    chunks.sort(key=lambda c: (-c.score, str(c.document_id), c.position))
    return chunks[: settings.top_k]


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
