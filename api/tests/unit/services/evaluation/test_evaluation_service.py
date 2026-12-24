"""Evaluation service: request checks before any provider call, and the workspace embedder. No network."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from uuid import UUID

import pytest

from enums.evaluation import MetricGroup, MetricName
from enums.providers import EmbeddingPurpose, ProviderErrorKind
from libs.caller import WorkspaceId
from services.embeddings.contracts import (
    EmbeddingError,
    EmbeddingPlugin,
    EmbeddingPluginManifest,
    RawEmbeddings,
    UsageEntry,
    Vector,
)
from services.embeddings.service import EmbeddingService
from services.evaluation.contracts import (
    METRICS,
    EvaluationRow,
    InvalidEvaluationRequestError,
    JudgeModel,
    ModelChoice,
    RowScore,
    ScoringCallError,
    ScoringRequest,
    ScoringResult,
    TextEmbedder,
)
from services.evaluation.service import EvaluationService

WS = WorkspaceId(UUID(int=1))
JUDGE = ModelChoice("openai", "gpt-judge")
EMBEDDING = ModelChoice("fake", "embed-1")
ROW = EvaluationRow(question="Q?", answer="A.", contexts=("C.",), expected_answer="A.")


@dataclass
class FakeEmbeddingPlugin:
    error: EmbeddingError | None = None

    @property
    def manifest(self) -> EmbeddingPluginManifest:
        return EmbeddingPluginManifest("fake", "Fake", 8, 1000)

    def embed(
        self, credentials: Mapping[str, str], model: str, texts: Sequence[str], purpose: EmbeddingPurpose
    ) -> RawEmbeddings:
        if self.error is not None:
            raise self.error
        return RawEmbeddings(vectors=[[3.0, 4.0] for _ in texts], input_tokens=1)


@dataclass
class FakeCatalog:
    plugin: FakeEmbeddingPlugin

    def find(self, name: str) -> EmbeddingPlugin | None:
        return self.plugin if name == "fake" else None

    def all(self) -> list[EmbeddingPlugin]:
        return [self.plugin]


@dataclass
class Credentials:
    saved: dict[str, dict[str, str]] = field(default_factory=lambda: {"openai": {"api_key": "j"}, "fake": {"k": "v"}})

    def get(self, workspace_id: WorkspaceId, provider: str) -> Mapping[str, str] | None:
        return self.saved.get(provider)

    def configured(self, workspace_id: WorkspaceId) -> set[str]:
        return set(self.saved)


class NoDocumentCache:
    def get_many(
        self, workspace_id: WorkspaceId, provider: str, model: str, hashes: Sequence[str]
    ) -> dict[str, Vector]:
        return {}

    def put_many(self, workspace_id: WorkspaceId, provider: str, model: str, entries: Mapping[str, Vector]) -> None:
        return None


class NoQueryCache:
    def get(self, workspace_id: WorkspaceId, provider: str, model: str, text_hash: str) -> Vector | None:
        return None

    def put(self, workspace_id: WorkspaceId, provider: str, model: str, text_hash: str, vector: Vector) -> None:
        return None


@dataclass
class Ledger:
    entries: list[UsageEntry] = field(default_factory=list)

    def record(self, workspace_id: WorkspaceId, entry: UsageEntry) -> None:
        self.entries.append(entry)


@dataclass
class RecordingScorer:
    calls: list[tuple[list[MetricName], JudgeModel | None, TextEmbedder | None]] = field(default_factory=list)
    criteria: list[tuple[str, ...]] = field(default_factory=list)

    def score(
        self,
        rows: Sequence[EvaluationRow],
        metrics: Sequence[MetricName],
        judge: JudgeModel | None,
        embedder: TextEmbedder | None,
        criteria: Sequence[str] = (),
    ) -> ScoringResult:
        self.criteria.append(tuple(criteria))
        self.calls.append((list(metrics), judge, embedder))
        return ScoringResult(rows=[RowScore(scores={}) for _ in rows])


@dataclass
class Setup:
    scorer: RecordingScorer = field(default_factory=RecordingScorer)
    credentials: Credentials = field(default_factory=Credentials)
    plugin: FakeEmbeddingPlugin = field(default_factory=FakeEmbeddingPlugin)
    ledger: Ledger = field(default_factory=Ledger)

    def service(self) -> EvaluationService:
        embeddings = EmbeddingService(
            plugins=FakeCatalog(self.plugin),
            credentials=self.credentials,
            documents=NoDocumentCache(),
            queries=NoQueryCache(),
            usage=self.ledger,
        )
        return EvaluationService(scorer=self.scorer, credentials=self.credentials, embeddings=embeddings)


def test_lists_every_metric_with_its_needs() -> None:
    infos = Setup().service().metrics()

    assert [i.name for i in infos] == list(MetricName)
    faithfulness = METRICS[MetricName.FAITHFULNESS]
    assert faithfulness.group is MetricGroup.ANSWER
    assert faithfulness.needs_contexts
    assert not faithfulness.needs_embedding
    similarity = METRICS[MetricName.SEMANTIC_SIMILARITY]
    assert similarity.needs_embedding
    assert not similarity.needs_judge


def test_passes_the_judge_and_metrics_in_request_order_without_duplicates() -> None:
    setup = Setup()

    result = setup.service().score(
        WS, [ROW], ScoringRequest(metrics=["context_recall", "faithfulness", "context_recall"], judge=JUDGE)
    )

    metrics, judge, embedder = setup.scorer.calls[0]
    assert metrics == [MetricName.CONTEXT_RECALL, MetricName.FAITHFULNESS]
    assert judge == JudgeModel("openai", "gpt-judge", {"api_key": "j"})
    assert embedder is None
    assert len(result.rows) == 1


@pytest.mark.parametrize(
    ("metrics", "code"),
    [([], "no_metrics"), (["faithfulness", "bleu"], "unknown_metric"), (["answer_relevancy"], "embedding_required")],
)
def test_rejects_bad_requests_before_scoring(metrics: list[str], code: str) -> None:
    setup = Setup()

    with pytest.raises(InvalidEvaluationRequestError) as caught:
        setup.service().score(WS, [ROW], ScoringRequest(metrics=metrics, judge=JUDGE))

    assert caught.value.code == code
    assert setup.scorer.calls == []


def test_rejects_a_judge_provider_without_credentials() -> None:
    setup = Setup()
    del setup.credentials.saved["openai"]

    with pytest.raises(InvalidEvaluationRequestError) as caught:
        setup.service().score(WS, [ROW], ScoringRequest(metrics=["faithfulness"], judge=JUDGE))

    assert caught.value.code == "judge_not_configured"


def test_rejects_an_embedding_provider_that_cannot_embed() -> None:
    with pytest.raises(InvalidEvaluationRequestError) as caught:
        Setup().service().score(
            WS,
            [ROW],
            ScoringRequest(metrics=["semantic_similarity"], judge=JUDGE, embedding=ModelChoice("nobody", "m")),
        )

    assert caught.value.code == "embedding_not_ready"


def test_semantic_similarity_alone_needs_no_judge() -> None:
    setup = Setup()
    del setup.credentials.saved["openai"]

    setup.service().score(WS, [ROW], ScoringRequest(metrics=["semantic_similarity"], judge=JUDGE, embedding=EMBEDDING))

    _, judge, embedder = setup.scorer.calls[0]
    assert judge is None
    assert embedder is not None


def test_criteria_need_a_judge_and_no_metric() -> None:
    setup = Setup()

    setup.service().score(WS, [ROW], ScoringRequest(metrics=[], judge=JUDGE, criteria=["Is polite."]))
    # Nothing to check in these rows, but another row of the evaluation has a criterion.
    setup.service().score(WS, [ROW], ScoringRequest(metrics=[], judge=JUDGE, own_criteria=True))

    assert setup.scorer.criteria == [("Is polite.",), ()]
    assert all(judge is not None for _, judge, _ in setup.scorer.calls)
    with pytest.raises(InvalidEvaluationRequestError) as caught:
        setup.service().check(
            WS, ScoringRequest(["semantic_similarity"], judge=None, embedding=EMBEDDING, own_criteria=True)
        )
    assert caught.value.code == "judge_not_configured"


def test_no_rows_means_no_scoring() -> None:
    setup = Setup()

    result = setup.service().score(WS, [], ScoringRequest(metrics=["faithfulness"], judge=JUDGE))

    assert result.rows == []
    assert setup.scorer.calls == []


def test_workspace_embedder_embeds_queries_and_records_usage() -> None:
    setup = Setup()
    setup.service().score(WS, [ROW], ScoringRequest(metrics=["semantic_similarity"], judge=JUDGE, embedding=EMBEDDING))
    embedder = setup.scorer.calls[0][2]
    assert embedder is not None

    vector = embedder.embed("hello")

    assert vector == pytest.approx((0.6, 0.8))
    assert [e.purpose for e in setup.ledger.entries] == [EmbeddingPurpose.QUERY]


@pytest.mark.parametrize(("kind", "retryable"), [(ProviderErrorKind.RATE_LIMIT, True), (ProviderErrorKind.AUTH, False)])
def test_workspace_embedder_turns_provider_errors_into_scoring_errors(kind: ProviderErrorKind, retryable: bool) -> None:
    setup = Setup()
    setup.service().score(WS, [ROW], ScoringRequest(metrics=["semantic_similarity"], judge=JUDGE, embedding=EMBEDDING))
    embedder = setup.scorer.calls[0][2]
    assert embedder is not None
    setup.plugin.error = EmbeddingError(kind, "no")

    with pytest.raises(ScoringCallError) as caught:
        embedder.embed("hello")

    assert (caught.value.source, caught.value.kind, caught.value.retryable) == ("embedding", kind, retryable)
