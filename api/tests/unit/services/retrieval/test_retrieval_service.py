from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from enums.knowledge import RetrievalMethod
from enums.providers import ProviderErrorKind
from libs.caller import AppId, RoleId, WorkspaceId
from services.embeddings.contracts import EmbeddedTexts, EmbeddingError
from services.external_knowledge.contracts import ExternalApiId, ExternalCallError, ExternalQuery, ExternalRecord
from services.knowledge.contracts import (
    AppKnowledge,
    AppRetrievalSettings,
    DocumentId,
    EmbeddingChoice,
    ExternalSource,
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
    ParentSegment,
    Requester,
    RetrievalWarning,
    RetrievedChunk,
    SearchScope,
)
from services.retrieval.service import RetrievalService

WORKSPACE, KB = WorkspaceId(uuid4()), KnowledgeBaseId(uuid4())
ROLE = RoleId(uuid4())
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
    retrieval: RetrievalSettings | None = None,
    settings: KnowledgeBaseSettings | None = None,
    embedding_dimension: int | None = 3,
) -> KnowledgeBaseRecord:
    settings = settings or KnowledgeBaseSettings(
        name="KB", embedding=EmbeddingChoice("fake", "small"), retrieval=retrieval or RetrievalSettings()
    )
    return KnowledgeBaseRecord(
        id=KB,
        settings=settings,
        embedding_dimension=embedding_dimension,
        role_ids=(ROLE,),
        document_count=1,
        created_at=datetime.now(UTC),
    )


@dataclass
class FakeIndex:
    vector_hits: list[Candidate] = field(default_factory=list)
    keyword_hits: list[Candidate] = field(default_factory=list)
    parent_rows: list[ParentSegment] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)
    readable: bool = True

    def can_read(self, scope: SearchScope) -> bool:
        self.calls.append("can_read")
        return self.readable

    def vector_search(self, scope: SearchScope, query_vector: Sequence[float], limit: int) -> list[Candidate]:
        self.calls.append("vector")
        return list(self.vector_hits)

    def keyword_search(
        self, scope: SearchScope, query_tokens: Sequence[str], query_vector: Sequence[float] | None, limit: int
    ) -> list[Candidate]:
        self.calls.append("keyword" if query_vector is None else "keyword+vector")
        return list(self.keyword_hits)

    def parents(self, scope: SearchScope, parent_ids: Sequence[SegmentId]) -> list[ParentSegment]:
        return [p for p in self.parent_rows if p.segment_id in parent_ids]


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

    result = service(index).retrieve(WORKSPACE, KB, Requester(role_ids=(ROLE,)), "nghỉ phép")

    assert index.calls == ["vector", "keyword+vector"]
    assert len(result.chunks) == 3
    for chunk in result.chunks:
        assert chunk.score == pytest.approx(0.7 * (chunk.vector_score or 0) + 0.3 * (chunk.keyword_score or 0))
    by_content = {c.content: c for c in result.chunks}
    assert by_content["lương tháng"].keyword_score == 0.0
    assert by_content["nghỉ phép"].keyword_score == pytest.approx(1.0)
    assert [c.score for c in result.chunks] == sorted((c.score for c in result.chunks), reverse=True)


def test_the_threshold_applies_to_the_fused_score_not_to_vector_hits() -> None:
    lifted = candidate("nghỉ phép", 0.5)  # 0.7 × 0.5 + 0.3 × 1.0 = 0.65
    weak = candidate("lương tháng", 0.6)  # 0.42
    index = FakeIndex(vector_hits=[weak, lifted], keyword_hits=[lifted])
    record = base(RetrievalSettings(score_threshold=0.6))

    result = service(index, record).retrieve(WORKSPACE, KB, Requester(role_ids=(ROLE,)), "nghỉ phép")

    assert [c.content for c in result.chunks] == ["nghỉ phép"]


def test_top_k_keeps_the_best_after_scoring() -> None:
    hits = [candidate(f"đoạn {i}", i / 10) for i in range(6)]
    index = FakeIndex(vector_hits=hits)
    record = base(RetrievalSettings(method=RetrievalMethod.VECTOR, top_k=2))

    result = service(index, record).retrieve(WORKSPACE, KB, Requester(role_ids=(ROLE,)), "câu hỏi")

    assert index.calls == ["vector"]
    assert [c.vector_score for c in result.chunks] == [0.5, 0.4]
    assert all(c.keyword_score is None for c in result.chunks)


def test_without_vectors_or_with_a_failing_embedder_only_keywords_are_searched() -> None:
    hit = candidate("nghỉ phép", None)

    no_vectors = service(FakeIndex(keyword_hits=[hit]), base(embedding_dimension=None))
    failing = service(FakeIndex(keyword_hits=[hit]), fail=True)

    for svc, warning in ((no_vectors, RetrievalWarning.NO_VECTORS), (failing, RetrievalWarning.QUERY_EMBEDDING_FAILED)):
        result = svc.retrieve(WORKSPACE, KB, Requester(role_ids=(ROLE,)), "nghỉ phép")
        assert result.method is RetrievalMethod.FULL_TEXT
        assert result.warnings == (warning,)
        assert result.chunks[0].score == pytest.approx(1.0)
        assert result.chunks[0].vector_score is None


def test_no_roles_or_an_empty_question_searches_nothing() -> None:
    index = FakeIndex(vector_hits=[candidate("x", 0.9)])

    assert service(index).retrieve(WORKSPACE, KB, Requester(role_ids=()), "nghỉ phép").chunks == ()
    assert service(index).retrieve(WORKSPACE, KB, Requester(role_ids=(ROLE,)), " ​ ").chunks == ()
    assert index.calls == []


def test_a_question_without_keywords_still_searches_vectors() -> None:
    index = FakeIndex(vector_hits=[candidate("x", 0.9)])

    result = service(index).retrieve(WORKSPACE, KB, Requester(role_ids=(ROLE,)), "?!")

    assert index.calls == ["vector"]
    assert result.warnings == (RetrievalWarning.NO_KEYWORDS,)
    assert len(result.chunks) == 1


def test_parent_child_returns_each_parent_once_scored_by_its_best_child() -> None:
    first, second = SegmentId(uuid4()), SegmentId(uuid4())
    children = [candidate("a", 0.9, first), candidate("b", 0.8, second), candidate("c", 0.7, first)]
    parents = [ParentSegment(first, "parent one", 0, 1), ParentSegment(second, "parent two", 1, 2)]
    index = FakeIndex(vector_hits=children, parent_rows=parents)
    settings = replace(
        base().settings,
        chunking=ParentChildChunking(),
        retrieval=RetrievalSettings(method=RetrievalMethod.VECTOR, top_k=3),
    )

    result = service(index, base(settings=settings)).retrieve(WORKSPACE, KB, Requester(role_ids=(ROLE,)), "q")

    assert [c.content for c in result.chunks] == ["parent one", "parent two"]
    one = result.chunks[0]
    assert (one.segment_id, one.page, one.score) == (first, 1, pytest.approx(0.9))
    assert [child.content for child in one.children] == ["a", "c"]
    assert all(c.parent_id is None for c in result.chunks)


def test_top_k_counts_children_so_parents_can_be_fewer() -> None:
    parent = SegmentId(uuid4())
    children = [candidate(str(i), 0.9 - i / 10, parent) for i in range(4)]
    settings = replace(
        base().settings,
        chunking=ParentChildChunking(),
        retrieval=RetrievalSettings(method=RetrievalMethod.VECTOR, top_k=4),
    )
    index = FakeIndex(vector_hits=children, parent_rows=[ParentSegment(parent, "p", 0, None)])

    result = service(index, base(settings=settings)).retrieve(WORKSPACE, KB, Requester(role_ids=(ROLE,)), "q")

    assert len(result.chunks) == 1
    assert len(result.chunks[0].children) == 4


def test_an_enabled_rerank_model_reorders_the_results() -> None:
    @dataclass
    class Reverse:
        def rerank(self, query: str, chunks: Sequence[RetrievedChunk], top_n: int) -> list[RetrievedChunk]:
            return list(reversed(chunks))[:top_n]

    hits = [candidate("a", 0.9), candidate("b", 0.5)]
    record = base(RetrievalSettings(method=RetrievalMethod.VECTOR, rerank_enabled=True))
    svc = RetrievalService(
        FakeBases(record), FakeApps(), FakeIndex(vector_hits=hits), FakeEmbedder(), FakeExternal(), reranker=Reverse()
    )

    assert [c.content for c in svc.retrieve(WORKSPACE, KB, Requester(role_ids=(ROLE,)), "q").chunks] == ["b", "a"]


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


def test_an_app_merges_its_bases_by_score_and_cuts_with_its_own_settings() -> None:
    first, second = KnowledgeBaseId(uuid4()), KnowledgeBaseId(uuid4())
    vector_only = RetrievalSettings(method=RetrievalMethod.VECTOR, top_k=1, score_threshold=0.95)
    records = {kb: replace(base(vector_only), id=kb) for kb in (first, second)}
    index = IndexPerBase({first: [candidate("a1", 0.6), candidate("a2", 0.3)], second: [candidate("b1", 0.8)]})
    apps = FakeApps(AppKnowledge((first, second), AppRetrievalSettings(top_k=2, score_threshold=0.5)))
    svc = RetrievalService(ManyBases(records), apps, index, FakeEmbedder(), FakeExternal())

    result = svc.retrieve_for_app(WORKSPACE, AppId(uuid4()), Requester(role_ids=(ROLE,)), "q")

    assert index.limits == [2, 2]  # each base returns the app's top_k; its own top_k and threshold do not apply
    assert [c.content for c in result.chunks] == ["b1", "a1"]
    assert [c.knowledge_base_id for c in result.chunks] == [second, first]
    assert result.searched


def test_an_app_without_bases_searches_nothing() -> None:
    index = FakeIndex(vector_hits=[candidate("x", 0.9)])

    result = service(index).retrieve_for_app(WORKSPACE, AppId(uuid4()), Requester(role_ids=(ROLE,)), "q")

    assert (result.chunks, result.searched, index.calls) == ((), False, [])


@dataclass
class ReadableBy:
    """`SearchIndex` whose `can_read` answers from a table of base and role, and records each question."""

    readers: dict[KnowledgeBaseId, set[RoleId]]
    asked: list[SearchScope] = field(default_factory=list)

    def can_read(self, scope: SearchScope) -> bool:
        self.asked.append(scope)
        return bool(self.readers.get(scope.knowledge_base_id, set()) & set(scope.role_ids))

    def vector_search(self, scope: SearchScope, query_vector: Sequence[float], limit: int) -> list[Candidate]:
        raise AssertionError("listing bases searches nothing")

    def keyword_search(
        self, scope: SearchScope, query_tokens: Sequence[str], query_vector: Sequence[float] | None, limit: int
    ) -> list[Candidate]:
        raise AssertionError("listing bases searches nothing")

    def parents(self, scope: SearchScope, parent_ids: Sequence[SegmentId]) -> list[ParentSegment]:
        return []


def named_base(kb_id: KnowledgeBaseId, name: str, description: str = "") -> KnowledgeBaseRecord:
    return replace(base(settings=KnowledgeBaseSettings(name=name, description=description)), id=kb_id)


def test_an_app_lists_only_the_bases_the_requesters_roles_may_read_in_its_own_order() -> None:
    warranty, pricing, payroll = (KnowledgeBaseId(uuid4()) for _ in range(3))
    other_role = RoleId(uuid4())
    records = {
        warranty: named_base(warranty, "Warranty", "terms and duration per model"),
        pricing: named_base(pricing, "Pricing"),
        payroll: named_base(payroll, "Payroll", "salaries"),
    }
    index = ReadableBy({warranty: {ROLE}, pricing: {other_role}, payroll: {ROLE, other_role}})
    apps = FakeApps(AppKnowledge((payroll, pricing, warranty)))
    svc = RetrievalService(ManyBases(records), apps, index, FakeEmbedder(), FakeExternal())

    listed = svc.readable_knowledge_bases(WORKSPACE, AppId(uuid4()), Requester(role_ids=(ROLE, ROLE)))

    assert [(b.id, b.name, b.description) for b in listed] == [
        (payroll, "Payroll", "salaries"),
        (warranty, "Warranty", "terms and duration per model"),
    ]
    assert {(s.workspace_id, s.role_ids) for s in index.asked} == {(WORKSPACE, (ROLE,))}


def test_listing_bases_without_roles_or_bases_names_nothing() -> None:
    kb = KnowledgeBaseId(uuid4())
    index = ReadableBy({kb: {ROLE}})
    with_base = RetrievalService(
        ManyBases({kb: named_base(kb, "HR")}), FakeApps(AppKnowledge((kb,))), index, FakeEmbedder(), FakeExternal()
    )

    assert with_base.readable_knowledge_bases(WORKSPACE, AppId(uuid4()), Requester(role_ids=())) == []
    assert index.asked == []
    assert service(FakeIndex()).readable_knowledge_bases(WORKSPACE, AppId(uuid4()), Requester(role_ids=(ROLE,))) == []


def test_listing_bases_skips_a_base_deleted_after_the_app_settings_were_read() -> None:
    kept, deleted = KnowledgeBaseId(uuid4()), KnowledgeBaseId(uuid4())

    class SomeBases:
        def get_knowledge_base(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> KnowledgeBaseRecord:
            if kb_id == deleted:
                raise KnowledgeBaseNotFoundError
            return named_base(kb_id, "Kept")

    apps = FakeApps(AppKnowledge((deleted, kept)))
    svc = RetrievalService(SomeBases(), apps, ReadableBy({kept: {ROLE}}), FakeEmbedder(), FakeExternal())

    listed = svc.readable_knowledge_bases(WORKSPACE, AppId(uuid4()), Requester(role_ids=(ROLE,)))

    assert [b.id for b in listed] == [kept]


def external_base(**retrieval: object) -> KnowledgeBaseRecord:
    settings = KnowledgeBaseSettings(
        name="Ext",
        retrieval=RetrievalSettings(**retrieval),  # pyrefly: ignore[bad-argument-type]
        external=ExternalSource(api_id=ExternalApiId(uuid4()), knowledge_id="docs"),
    )
    return base(settings=settings, embedding_dimension=None)


def test_an_external_base_asks_its_service_with_the_requester_and_cuts_the_records() -> None:
    records = [ExternalRecord("a", 0.4, "A"), ExternalRecord("b", 0.9, None), ExternalRecord("c", 0.7, "C")]
    external = FakeExternal(records=records)
    index = FakeIndex()
    svc = RetrievalService(FakeBases(external_base(top_k=2)), FakeApps(), index, FakeEmbedder(), external)
    requester = Requester(role_ids=(ROLE,), subject="user-1", attributes={"name": "An"})

    result = svc.retrieve(WORKSPACE, KB, requester, "  nghỉ phép  ")

    assert index.calls == ["can_read"]
    query, asked = external.asked[0]
    assert (query.knowledge_id, query.query, query.top_k, query.score_threshold) == ("docs", "nghỉ phép", 2, 0.0)
    assert asked == requester
    assert [(c.content, c.document_name, c.document_id, c.segment_id) for c in result.chunks] == [
        ("b", "", None, None),
        ("c", "C", None, None),
    ]
    assert result.method is None


def test_an_external_base_is_not_asked_without_read_access() -> None:
    external = FakeExternal(records=[ExternalRecord("secret", 1.0, None)])
    svc = RetrievalService(FakeBases(external_base()), FakeApps(), FakeIndex(readable=False), FakeEmbedder(), external)

    assert svc.retrieve(WORKSPACE, KB, Requester(role_ids=(ROLE,)), "q").chunks == ()
    assert external.asked == []


def test_a_failing_external_service_finds_nothing_with_a_warning() -> None:
    external = FakeExternal(fail=True)
    svc = RetrievalService(FakeBases(external_base()), FakeApps(), FakeIndex(), FakeEmbedder(), external)

    result = svc.retrieve(WORKSPACE, KB, Requester(role_ids=(ROLE,)), "q")

    assert (result.chunks, result.warnings) == ((), (RetrievalWarning.EXTERNAL_FAILED,))
