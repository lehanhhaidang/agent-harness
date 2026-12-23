from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from domain.knowledge.properties import InvalidPropertyError, PropertyCondition, PropertyField
from enums.accounts import WorkspaceRole
from enums.knowledge import FusionMode, PropertyOperator, PropertyType, RetrievalMethod
from enums.providers import ProviderErrorKind
from libs.caller import AccountId, AdminCaller, AppId, WorkspaceId
from services.embeddings.contracts import EmbeddedTexts, EmbeddingError
from services.external_knowledge.contracts import ExternalApiId, ExternalCallError, ExternalQuery, ExternalRecord
from services.knowledge.contracts import (
    AppKnowledge,
    AppRetrievalSettings,
    DocumentId,
    EmbeddingChoice,
    ExternalSource,
    InvalidKnowledgeSettingsError,
    KnowledgeBaseId,
    KnowledgeBaseNotFoundError,
    KnowledgeBaseRecord,
    KnowledgeBaseSettings,
    ParentChildChunking,
    RetrievalSettings,
    SegmentId,
)
from services.retrieval.contracts import (
    Candidate,
    ContextWindow,
    DocumentContextRequest,
    ParentSegment,
    Requester,
    RerankError,
    RerankRequest,
    RetrievalWarning,
    RetrievedChunk,
    SearchScope,
)
from services.retrieval.service import RetrievalService

WORKSPACE, KB = WorkspaceId(uuid4()), KnowledgeBaseId(uuid4())
DOC = DocumentId(uuid4())


def candidate(content: str, vector_score: float | None, parent: SegmentId | None = None) -> Candidate:
    return Candidate(
        segment_id=SegmentId(uuid4()),
        document_id=DOC,
        document_name="doc.txt",
        content=content,
        position=0,
        page=None,
        parent_id=parent,
        vector_score=vector_score,
    )


def base(
    settings: KnowledgeBaseSettings | None = None,
    embedding_dimension: int | None = 3,
) -> KnowledgeBaseRecord:
    settings = settings or KnowledgeBaseSettings(name="KB", embedding=EmbeddingChoice("fake", "small"))
    return KnowledgeBaseRecord(
        id=KB,
        settings=settings,
        embedding_dimension=embedding_dimension,
        document_count=1,
        created_at=datetime.now(UTC),
    )


@dataclass
class FakeIndex:
    vector_hits: list[Candidate] = field(default_factory=list)
    keyword_hits: list[Candidate] = field(default_factory=list)
    parent_rows: list[ParentSegment] = field(default_factory=list)
    context_rows: list[RetrievedChunk] = field(default_factory=list)
    context_windows: list[ContextWindow] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)
    scopes: list[SearchScope] = field(default_factory=list)
    values: dict[str, list[str]] = field(default_factory=dict)

    def vector_search(self, scope: SearchScope, query_vector: Sequence[float], limit: int) -> list[Candidate]:
        self.calls.append("vector")
        return list(self.vector_hits)

    def keyword_search(
        self, scope: SearchScope, query_tokens: Sequence[str], query_vector: Sequence[float] | None, limit: int
    ) -> list[Candidate]:
        self.scopes.append(scope)
        self.calls.append("keyword" if query_vector is None else "keyword+vector")
        return list(self.keyword_hits)

    def parents(self, scope: SearchScope, parent_ids: Sequence[SegmentId]) -> list[ParentSegment]:
        return [p for p in self.parent_rows if p.segment_id in parent_ids]

    def values_in_use(self, scope: SearchScope, names: Sequence[str], limit: int) -> dict[str, list[str]]:
        self.scopes.append(scope)
        return {name: self.values[name][:limit] for name in names if name in self.values}

    def read_context(self, window: ContextWindow) -> list[RetrievedChunk]:
        self.context_windows.append(window)
        return list(self.context_rows)


@dataclass
class FakeBases:
    record: KnowledgeBaseRecord

    def get_knowledge_base(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> KnowledgeBaseRecord:
        return self.record


@dataclass
class FakeExternal:
    records: list[ExternalRecord] = field(default_factory=list)
    fail: bool = False
    asked: list[tuple[ExternalQuery, Requester]] = field(default_factory=list)

    def search(
        self, workspace_id: WorkspaceId, source: ExternalSource, query: ExternalQuery, requester: Requester
    ) -> list[ExternalRecord]:
        self.asked.append((query, requester))
        if self.fail:
            raise ExternalCallError("down")
        return list(self.records)


@dataclass
class FakeApps:
    knowledge: AppKnowledge = field(default_factory=AppKnowledge)

    def get_app_knowledge(self, workspace_id: WorkspaceId, app_id: AppId) -> AppKnowledge:
        return self.knowledge


@dataclass
class FakeEmbedder:
    fail: bool = False

    def embed_query(self, workspace_id: WorkspaceId, provider: str, model: str, text: str) -> EmbeddedTexts:
        if self.fail:
            raise EmbeddingError(ProviderErrorKind.UNAVAILABLE, "down")
        return EmbeddedTexts(vectors=[(1.0, 0.0, 0.0)], billed_tokens=1, cached=0)


def service(index: FakeIndex, record: KnowledgeBaseRecord | None = None, fail: bool = False) -> RetrievalService:
    return RetrievalService(
        knowledge_bases=FakeBases(record or base()),
        apps=FakeApps(),
        index=index,
        embedder=FakeEmbedder(fail),
        external=FakeExternal(),
    )


def test_hybrid_unions_candidates_once_and_scores_both_on_one_scale() -> None:
    both = candidate("nghỉ phép năm", 0.8)
    vector_only = candidate("lương tháng", 0.9)
    keyword_only = candidate("nghỉ phép", 0.1)
    index = FakeIndex(vector_hits=[vector_only, both], keyword_hits=[both, keyword_only])

    result = service(index).retrieve(
        WORKSPACE, KB, Requester(), "nghỉ phép", RetrievalSettings(fusion_mode=FusionMode.WEIGHTED)
    )

    assert index.calls == ["vector", "keyword+vector"]
    assert len(result.chunks) == 3
    for chunk in result.chunks:
        assert chunk.score == pytest.approx(0.7 * (chunk.vector_score or 0) + 0.3 * (chunk.keyword_score or 0))
    by_content = {c.content: c for c in result.chunks}
    assert by_content["lương tháng"].keyword_score == 0.0
    assert by_content["nghỉ phép"].keyword_score == pytest.approx(1.0)
    assert [c.score for c in result.chunks] == sorted((c.score for c in result.chunks), reverse=True)


def test_rrf_hybrid_promotes_candidates_strong_in_both_branches() -> None:
    strong_both = candidate("Huyết Luyện Tử", 0.46)
    vector_only = candidate("Thất Huyết Đồng", 0.48)
    keyword_only = candidate("tu luyện", 0.1)
    index = FakeIndex(vector_hits=[vector_only, strong_both], keyword_hits=[strong_both, keyword_only])

    result = service(index).retrieve(
        WORKSPACE, KB, Requester(), "Huyết Luyện Tử", RetrievalSettings(fusion_mode=FusionMode.RRF, vector_weight=0.5)
    )

    assert result.chunks[0].content == "Huyết Luyện Tử"
    assert 0.0 < result.chunks[0].score <= 1.0


def test_the_threshold_applies_to_the_fused_score_not_to_vector_hits() -> None:
    lifted = candidate("nghỉ phép", 0.5)  # 0.7 × 0.5 + 0.3 × 1.0 = 0.65
    weak = candidate("lương tháng", 0.6)  # 0.42
    index = FakeIndex(vector_hits=[weak, lifted], keyword_hits=[lifted])

    result = service(index).retrieve(
        WORKSPACE, KB, Requester(), "nghỉ phép", RetrievalSettings(fusion_mode=FusionMode.WEIGHTED, score_threshold=0.6)
    )

    assert [c.content for c in result.chunks] == ["nghỉ phép"]


def test_top_k_keeps_the_best_after_scoring() -> None:
    hits = [candidate(f"đoạn {i}", i / 10) for i in range(6)]
    index = FakeIndex(vector_hits=hits)

    result = service(index).retrieve(
        WORKSPACE, KB, Requester(), "câu hỏi", RetrievalSettings(method=RetrievalMethod.VECTOR, top_k=2)
    )

    assert index.calls == ["vector"]
    assert [c.vector_score for c in result.chunks] == [0.5, 0.4]
    assert all(c.keyword_score is None for c in result.chunks)


def test_without_vectors_or_with_a_failing_embedder_only_keywords_are_searched() -> None:
    hit = candidate("nghỉ phép", None)

    no_vectors = service(FakeIndex(keyword_hits=[hit]), base(embedding_dimension=None))
    failing = service(FakeIndex(keyword_hits=[hit]), fail=True)

    for svc, warning in ((no_vectors, RetrievalWarning.NO_VECTORS), (failing, RetrievalWarning.QUERY_EMBEDDING_FAILED)):
        result = svc.retrieve(WORKSPACE, KB, Requester(), "nghỉ phép")
        assert result.method is RetrievalMethod.FULL_TEXT
        assert result.warnings == (warning,)
        assert result.chunks[0].score == pytest.approx(1.0)
        assert result.chunks[0].vector_score is None


def test_an_empty_question_searches_nothing() -> None:
    index = FakeIndex(vector_hits=[candidate("x", 0.9)])

    assert service(index).retrieve(WORKSPACE, KB, Requester(), " ​ ").chunks == ()
    assert index.calls == []


def test_a_question_without_keywords_still_searches_vectors() -> None:
    index = FakeIndex(vector_hits=[candidate("x", 0.9)])

    result = service(index).retrieve(WORKSPACE, KB, Requester(), "?!")

    assert index.calls == ["vector"]
    assert result.warnings == (RetrievalWarning.NO_KEYWORDS,)
    assert len(result.chunks) == 1


def test_parent_child_returns_each_parent_once_scored_by_its_best_child() -> None:
    first, second = SegmentId(uuid4()), SegmentId(uuid4())
    children = [candidate("a", 0.9, first), candidate("b", 0.8, second), candidate("c", 0.7, first)]
    parents = [ParentSegment(first, "parent one", 0, 1), ParentSegment(second, "parent two", 1, 2)]
    index = FakeIndex(vector_hits=children, parent_rows=parents)
    settings = replace(base().settings, chunking=ParentChildChunking())

    result = service(index, base(settings=settings)).retrieve(
        WORKSPACE, KB, Requester(), "q", RetrievalSettings(method=RetrievalMethod.VECTOR, top_k=3)
    )

    assert [c.content for c in result.chunks] == ["parent one", "parent two"]
    one = result.chunks[0]
    assert (one.segment_id, one.page, one.score) == (first, 1, pytest.approx(0.9))
    assert [child.content for child in one.children] == ["a", "c"]
    assert all(c.parent_id is None for c in result.chunks)


def test_the_heading_counts_as_keywords_and_is_returned() -> None:
    hits = [replace(candidate("mức phạt là tám phần trăm", None), heading="Điều 7"), candidate("mức phạt khác", None)]

    result = service(FakeIndex(keyword_hits=hits)).retrieve(
        WORKSPACE, KB, Requester(), "điều 7", RetrievalSettings(method=RetrievalMethod.FULL_TEXT)
    )

    assert result.chunks[0].heading == "Điều 7"
    assert (result.chunks[0].keyword_score or 0) > (result.chunks[1].keyword_score or 0)


def test_top_k_counts_children_so_parents_can_be_fewer() -> None:
    parent = SegmentId(uuid4())
    children = [candidate(str(i), 0.9 - i / 10, parent) for i in range(4)]
    settings = replace(base().settings, chunking=ParentChildChunking())
    index = FakeIndex(vector_hits=children, parent_rows=[ParentSegment(parent, "p", 0, None)])

    result = service(index, base(settings=settings)).retrieve(
        WORKSPACE, KB, Requester(), "q", RetrievalSettings(method=RetrievalMethod.VECTOR, top_k=4)
    )

    assert len(result.chunks) == 1
    assert len(result.chunks[0].children) == 4


def test_an_enabled_rerank_model_reorders_overfetched_pool_before_top_k() -> None:
    @dataclass
    class Reverse:
        seen_counts: list[int] = field(default_factory=list)

        def rerank(self, request: RerankRequest) -> list[RetrievedChunk]:
            self.seen_counts.append(len(request.chunks))
            return list(reversed(request.chunks))[: request.top_n]

    reranker = Reverse()
    hits = [candidate("a", 0.9), candidate("b", 0.7), candidate("c", 0.5)]
    retrieval_cfg = RetrievalSettings(
        method=RetrievalMethod.VECTOR,
        top_k=2,
        rerank_enabled=True,
        rerank_provider="openrouter",
        rerank_model="cohere/rerank-v3.5",
    )
    svc = RetrievalService(
        FakeBases(base()), FakeApps(), FakeIndex(vector_hits=hits), FakeEmbedder(), FakeExternal(), reranker=reranker
    )

    assert [c.content for c in svc.retrieve(WORKSPACE, KB, Requester(), "q", retrieval_cfg).chunks] == ["c", "b"]
    assert reranker.seen_counts == [3]


def test_failing_reranker_falls_back_to_fused_order_with_warning() -> None:
    class FailingReranker:
        def rerank(self, request: RerankRequest) -> list[RetrievedChunk]:
            del request
            raise RerankError("timeout")

    hits = [candidate("a", 0.9), candidate("b", 0.5)]
    retrieval_cfg = RetrievalSettings(
        method=RetrievalMethod.VECTOR,
        top_k=2,
        rerank_enabled=True,
        rerank_provider="openrouter",
        rerank_model="cohere/rerank-v3.5",
    )
    svc = RetrievalService(
        FakeBases(base()),
        FakeApps(),
        FakeIndex(vector_hits=hits),
        FakeEmbedder(),
        FakeExternal(),
        reranker=FailingReranker(),
    )

    result = svc.retrieve(WORKSPACE, KB, Requester(), "q", retrieval_cfg)
    assert [c.content for c in result.chunks] == ["a", "b"]
    assert result.warnings == (RetrievalWarning.RERANK_FAILED,)


@dataclass
class ManyBases:
    records: dict[KnowledgeBaseId, KnowledgeBaseRecord]

    def get_knowledge_base(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> KnowledgeBaseRecord:
        return self.records[kb_id]


@dataclass
class IndexPerBase:
    hits: dict[KnowledgeBaseId, list[Candidate]]
    limits: list[int] = field(default_factory=list)

    def can_read(self, scope: SearchScope) -> bool:
        return True

    def vector_search(self, scope: SearchScope, query_vector: Sequence[float], limit: int) -> list[Candidate]:
        self.limits.append(limit)
        return self.hits[scope.knowledge_base_id][:limit]

    def keyword_search(
        self, scope: SearchScope, query_tokens: Sequence[str], query_vector: Sequence[float] | None, limit: int
    ) -> list[Candidate]:
        return []

    def parents(self, scope: SearchScope, parent_ids: Sequence[SegmentId]) -> list[ParentSegment]:
        return []

    def values_in_use(self, scope: SearchScope, names: Sequence[str], limit: int) -> dict[str, list[str]]:
        del scope, names, limit
        return {}

    def read_context(self, window: ContextWindow) -> list[RetrievedChunk]:
        del window
        return []


def test_an_app_merges_its_bases_by_score_and_cuts_with_its_own_settings() -> None:
    first, second = KnowledgeBaseId(uuid4()), KnowledgeBaseId(uuid4())
    records = {kb: replace(base(), id=kb) for kb in (first, second)}
    index = IndexPerBase({first: [candidate("a1", 0.6), candidate("a2", 0.3)], second: [candidate("b1", 0.8)]})
    apps = FakeApps(
        AppKnowledge((first, second), AppRetrievalSettings(method=RetrievalMethod.VECTOR, top_k=2, score_threshold=0.5))
    )
    svc = RetrievalService(ManyBases(records), apps, index, FakeEmbedder(), FakeExternal())

    result = svc.retrieve_for_app(WORKSPACE, AppId(uuid4()), Requester(), "q")

    assert index.limits == [50, 50]  # over-fetched before scoring; final result is cut by app's top_k and threshold
    assert [c.content for c in result.chunks] == ["b1", "a1"]
    assert [c.knowledge_base_id for c in result.chunks] == [second, first]
    assert result.searched


def test_app_rerank_runs_exactly_once_across_multiple_bases() -> None:
    @dataclass
    class CountingReranker:
        calls: int = 0

        def rerank(self, request: RerankRequest) -> list[RetrievedChunk]:
            self.calls += 1
            return list(reversed(request.chunks))[: request.top_n]

    first, second = KnowledgeBaseId(uuid4()), KnowledgeBaseId(uuid4())
    records = {kb: replace(base(), id=kb) for kb in (first, second)}
    index = IndexPerBase({first: [candidate("a1", 0.6)], second: [candidate("b1", 0.8)]})
    reranker = CountingReranker()
    apps = FakeApps(
        AppKnowledge(
            (first, second),
            AppRetrievalSettings(
                method=RetrievalMethod.VECTOR,
                top_k=2,
                rerank_enabled=True,
                rerank_provider="openrouter",
                rerank_model="cohere/rerank-v3.5",
            ),
        )
    )
    svc = RetrievalService(ManyBases(records), apps, index, FakeEmbedder(), FakeExternal(), reranker=reranker)

    result = svc.retrieve_for_app(WORKSPACE, AppId(uuid4()), Requester(), "q")

    assert reranker.calls == 1
    assert [c.content for c in result.chunks] == ["a1", "b1"]


def test_an_app_without_bases_searches_nothing() -> None:
    index = FakeIndex(vector_hits=[candidate("x", 0.9)])

    result = service(index).retrieve_for_app(WORKSPACE, AppId(uuid4()), Requester(), "q")

    assert (result.chunks, result.searched, index.calls) == ((), False, [])


def named_base(kb_id: KnowledgeBaseId, name: str, description: str = "") -> KnowledgeBaseRecord:
    return replace(base(settings=KnowledgeBaseSettings(name=name, description=description)), id=kb_id)


def test_an_app_lists_its_bases_in_its_own_order() -> None:
    warranty, pricing, payroll = (KnowledgeBaseId(uuid4()) for _ in range(3))
    records = {
        warranty: named_base(warranty, "Warranty", "terms and duration per model"),
        pricing: named_base(pricing, "Pricing"),
        payroll: named_base(payroll, "Payroll", "salaries"),
    }
    apps = FakeApps(AppKnowledge((payroll, pricing, warranty)))
    svc = RetrievalService(ManyBases(records), apps, FakeIndex(), FakeEmbedder(), FakeExternal())

    listed = svc.readable_knowledge_bases(WORKSPACE, AppId(uuid4()), Requester())

    assert [(b.id, b.name, b.description) for b in listed] == [
        (payroll, "Payroll", "salaries"),
        (pricing, "Pricing", ""),
        (warranty, "Warranty", "terms and duration per model"),
    ]


def test_listing_bases_of_an_app_without_bases_names_nothing() -> None:
    assert service(FakeIndex()).readable_knowledge_bases(WORKSPACE, AppId(uuid4()), Requester()) == []


def test_listing_bases_skips_a_base_deleted_after_the_app_settings_were_read() -> None:
    kept, deleted = KnowledgeBaseId(uuid4()), KnowledgeBaseId(uuid4())

    class SomeBases:
        def get_knowledge_base(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> KnowledgeBaseRecord:
            if kb_id == deleted:
                raise KnowledgeBaseNotFoundError
            return named_base(kb_id, "Kept")

    apps = FakeApps(AppKnowledge((deleted, kept)))
    svc = RetrievalService(SomeBases(), apps, FakeIndex(), FakeEmbedder(), FakeExternal())

    listed = svc.readable_knowledge_bases(WORKSPACE, AppId(uuid4()), Requester())

    assert [b.id for b in listed] == [kept]


def external_base() -> KnowledgeBaseRecord:
    settings = KnowledgeBaseSettings(
        name="Ext",
        external=ExternalSource(api_id=ExternalApiId(uuid4()), knowledge_id="docs"),
    )
    return base(settings=settings, embedding_dimension=None)


def test_an_external_base_asks_its_service_with_the_requester_and_cuts_the_records() -> None:
    records = [ExternalRecord("a", 0.4, "A"), ExternalRecord("b", 0.9, None), ExternalRecord("c", 0.7, "C")]
    external = FakeExternal(records=records)
    index = FakeIndex()
    svc = RetrievalService(FakeBases(external_base()), FakeApps(), index, FakeEmbedder(), external)
    requester = Requester(subject="user-1", attributes={"name": "An"})

    result = svc.retrieve(WORKSPACE, KB, requester, "  nghỉ phép  ", RetrievalSettings(top_k=2))

    assert index.calls == []
    query, asked = external.asked[0]
    assert (query.knowledge_id, query.query, query.top_k, query.score_threshold) == ("docs", "nghỉ phép", 2, 0.0)
    assert asked == requester
    assert [(c.content, c.document_name, c.document_id, c.segment_id) for c in result.chunks] == [
        ("b", "", None, None),
        ("c", "C", None, None),
    ]
    assert result.method is None


def test_a_failing_external_service_finds_nothing_with_a_warning() -> None:
    external = FakeExternal(fail=True)
    svc = RetrievalService(FakeBases(external_base()), FakeApps(), FakeIndex(), FakeEmbedder(), external)

    result = svc.retrieve(WORKSPACE, KB, Requester(), "q")

    assert (result.chunks, result.warnings) == ((), (RetrievalWarning.EXTERNAL_FAILED,))


def test_retrieve_uses_caller_supplied_top_k_and_score_threshold() -> None:
    hits = [candidate(f"p{i}", i / 10) for i in range(1, 7)]
    svc = service(FakeIndex(vector_hits=hits))

    custom = svc.retrieve(
        WORKSPACE,
        KB,
        Requester(),
        "q",
        RetrievalSettings(method=RetrievalMethod.VECTOR, top_k=4, score_threshold=0.4),
    )
    assert [c.vector_score for c in custom.chunks] == [0.6, 0.5, 0.4]

    cleared = svc.retrieve(
        WORKSPACE,
        KB,
        Requester(),
        "q",
        RetrievalSettings(method=RetrievalMethod.VECTOR, top_k=5, score_threshold=None),
    )
    assert [c.vector_score for c in cleared.chunks] == [0.6, 0.5, 0.4, 0.3, 0.2]


def test_read_document_context_clamps_window_and_caps_total_chars() -> None:
    rows = [
        RetrievedChunk(KB, DOC, "book.pdf", SegmentId(uuid4()), "x" * 7000, i, 1, 1.0, None, None) for i in (1, 2, 3)
    ]
    index = FakeIndex(context_rows=rows)
    apps = FakeApps(AppKnowledge((KB,)))
    svc = RetrievalService(FakeBases(base()), apps, index, FakeEmbedder(), FakeExternal())

    found = svc.read_document_context(DocumentContextRequest(WORKSPACE, AppId(uuid4()), Requester(), DOC, 2, 99, 99))

    assert len(found) == 1  # second 7000-char chunk would exceed MAX_CONTEXT_READ_CHARS (12,000)
    assert (index.context_windows[0].before, index.context_windows[0].after) == (5, 5)
    assert index.context_windows[0].knowledge_base_ids == (KB,)


def test_retrieve_many_reranks_children_before_expanding_parents() -> None:
    @dataclass
    class RecordingReranker:
        seen_contents: list[list[str]] = field(default_factory=list)

        def rerank(self, request: RerankRequest) -> list[RetrievedChunk]:
            self.seen_contents.append([chunk.content for chunk in request.chunks])
            return [replace(chunk, score=0.95 - i * 0.1) for i, chunk in enumerate(reversed(request.chunks))][
                : request.top_n
            ]

    @dataclass
    class ParentIndex(IndexPerBase):
        parent_map: dict[tuple[KnowledgeBaseId, SegmentId], ParentSegment] = field(default_factory=dict)

        def parents(self, scope: SearchScope, parent_ids: Sequence[SegmentId]) -> list[ParentSegment]:
            return [
                self.parent_map[(scope.knowledge_base_id, pid)]
                for pid in parent_ids
                if (scope.knowledge_base_id, pid) in self.parent_map
            ]

    first, second = KnowledgeBaseId(uuid4()), KnowledgeBaseId(uuid4())
    p1, p2 = SegmentId(uuid4()), SegmentId(uuid4())
    pc_settings = replace(base().settings, chunking=ParentChildChunking())
    records = {
        first: replace(base(settings=pc_settings), id=first),
        second: replace(base(settings=pc_settings), id=second),
    }
    index = ParentIndex(
        hits={
            first: [candidate("child-a", 0.9, p1)],
            second: [candidate("child-b", 0.6, p2)],
        },
        parent_map={
            (first, p1): ParentSegment(p1, "full parent A", 1, 10),
            (second, p2): ParentSegment(p2, "full parent B", 2, 20),
        },
    )
    reranker = RecordingReranker()
    apps = FakeApps(
        AppKnowledge(
            (first, second),
            AppRetrievalSettings(
                method=RetrievalMethod.VECTOR,
                top_k=2,
                rerank_enabled=True,
                rerank_provider="openrouter",
                rerank_model="cohere/rerank-v3.5",
            ),
        )
    )
    svc = RetrievalService(ManyBases(records), apps, index, FakeEmbedder(), FakeExternal(), reranker=reranker)

    result = svc.retrieve_for_app(WORKSPACE, AppId(uuid4()), Requester(), "q")

    assert reranker.seen_contents == [["child-a", "child-b"]]
    assert [c.content for c in result.chunks] == ["full parent B", "full parent A"]
    assert all(c.parent_id is None for c in result.chunks)


# ---------- document properties ----------

NOW = datetime(2026, 12, 23, 9, tzinfo=UTC)
STATUS = PropertyField("status", PropertyType.TEXT)
UNTIL = PropertyField("effective_to", PropertyType.DATE)
ACTIVE = PropertyCondition("status", PropertyOperator.IS, "active")


def with_fields(kb_id: KnowledgeBaseId, *fields: PropertyField) -> KnowledgeBaseRecord:
    return replace(named_base(kb_id, "Base"), property_fields=fields)


def app_service(index: FakeIndex, knowledge: AppKnowledge, *records: KnowledgeBaseRecord) -> RetrievalService:
    bases = ManyBases({r.id: r for r in records})
    return RetrievalService(bases, FakeApps(knowledge), index, FakeEmbedder(), FakeExternal(), clock=lambda: NOW)


def test_the_admins_conditions_apply_to_every_search_and_today_is_the_day_of_the_search() -> None:
    until = PropertyCondition("effective_to", PropertyOperator.GTE, "today", or_empty=True)
    index = FakeIndex()
    svc = app_service(index, AppKnowledge((KB,), filters={KB: (ACTIVE, until)}), with_fields(KB, STATUS, UNTIL))

    svc.retrieve_for_app(WORKSPACE, AppId(uuid4()), Requester(), "leave")
    svc.read_document_context(DocumentContextRequest(WORKSPACE, AppId(uuid4()), Requester(), DOC, 2))

    resolved = (ACTIVE, replace(until, value="2026-12-23"))
    assert index.scopes
    assert all(scope.conditions == resolved for scope in index.scopes)
    assert index.context_windows[0].filters == {KB: resolved}


def test_the_models_filters_are_added_to_the_admins_conditions() -> None:
    expired = replace(ACTIVE, value="expired")
    index = FakeIndex()
    svc = app_service(index, AppKnowledge((KB,), filters={KB: (ACTIVE,)}), with_fields(KB, STATUS))

    svc.retrieve_for_app(WORKSPACE, AppId(uuid4()), Requester(), "leave", [expired])

    assert {scope.conditions for scope in index.scopes} == {(ACTIVE, expired)}


def test_a_filter_leaves_out_bases_without_its_field_unless_it_accepts_no_value() -> None:
    with_status, without = KnowledgeBaseId(uuid4()), KnowledgeBaseId(uuid4())
    knowledge = AppKnowledge((without, with_status))

    def searched(condition: PropertyCondition) -> set[KnowledgeBaseId]:
        index = FakeIndex()
        svc = app_service(index, knowledge, with_fields(with_status, STATUS), with_fields(without, UNTIL))
        assert svc.retrieve_for_app(WORKSPACE, AppId(uuid4()), Requester(), "leave", [condition]).searched
        return {scope.knowledge_base_id for scope in index.scopes}

    assert searched(ACTIVE) == {with_status}
    assert searched(replace(ACTIVE, or_empty=True)) == {with_status, without}


def test_a_filter_that_fits_no_base_is_refused_with_the_fields() -> None:
    svc = app_service(FakeIndex(), AppKnowledge((KB,)), with_fields(KB, STATUS, UNTIL))

    def search(condition: PropertyCondition) -> None:
        svc.retrieve_for_app(WORKSPACE, AppId(uuid4()), Requester(), "leave", [condition])

    with pytest.raises(InvalidPropertyError, match=r'no field "team".*status \(text\), effective_to \(date\)'):
        search(PropertyCondition("team", PropertyOperator.IS, "HR"))
    with pytest.raises(InvalidPropertyError, match=r"YYYY-MM-DD.*status \(text\)"):
        search(PropertyCondition("effective_to", PropertyOperator.GTE, "soon"))


def test_listed_values_come_from_documents_the_admins_conditions_let_through() -> None:
    index = FakeIndex(values={"status": [f"v{i:02}" for i in range(30)]})
    svc = app_service(index, AppKnowledge((KB,), filters={KB: (ACTIVE,)}), with_fields(KB, STATUS, UNTIL))

    [listed] = svc.readable_knowledge_bases(WORKSPACE, AppId(uuid4()), Requester())

    status, until = listed.fields
    assert (len(status.values), status.more_values) == (20, True)
    assert (until.values, until.more_values) == ((), False)
    assert index.scopes[0].conditions == (ACTIVE,)


def test_the_retrieval_test_checks_its_conditions() -> None:
    svc = app_service(FakeIndex(), AppKnowledge(), with_fields(KB, STATUS))
    caller = AdminCaller(account_id=AccountId(uuid4()), workspace_id=WORKSPACE, role=WorkspaceRole.ADMIN)

    with pytest.raises(InvalidKnowledgeSettingsError):
        svc.test(caller, KB, "leave", filters=[replace(ACTIVE, operator=PropertyOperator.LT)])
