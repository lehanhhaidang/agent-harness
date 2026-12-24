"""Records, ports, and errors of the evaluation slice (spec P7-01).

The slice scores rows on canonical metric names. A `Scorer` adapter does the scoring with a
library (Ragas); the service checks the request and supplies the judge and embedding models from
the workspace's providers, so the adapter never reads credentials or settings itself.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol

from enums.evaluation import MetricGroup, MetricName, ScoreProblem
from enums.providers import ProviderErrorKind
from libs.caller import WorkspaceId

Vector = tuple[float, ...]

# ---------- records ----------


@dataclass(frozen=True, slots=True)
class ModelChoice:
    provider: str
    model: str


@dataclass(frozen=True, slots=True)
class ScoringRequest:
    """What to score rows on, and the models to do it with."""

    metrics: Sequence[str]
    judge: ModelChoice | None
    embedding: ModelChoice | None = None
    criteria: Sequence[str] = ()
    """Checked on every row, besides the row's own."""
    own_criteria: bool = False
    """Some rows of the evaluation have a criterion of their own, maybe none of those scored now."""


@dataclass(frozen=True, slots=True)
class EvaluationRow:
    question: str
    answer: str
    contexts: tuple[str, ...] = ()
    expected_answer: str | None = None
    tools: tuple[str, ...] = ()
    """Names of the tools the agent called, in order."""
    criterion: str | None = None
    """What this answer alone has to meet, besides the shared criteria."""


@dataclass(frozen=True, slots=True)
class MetricInfo:
    name: MetricName
    group: MetricGroup
    needs_answer: bool
    needs_contexts: bool
    needs_expected_answer: bool
    needs_judge: bool
    needs_embedding: bool
    judge_calls: int = 0
    """About how many judge calls one answer takes, for the estimate before a run. Counted in the scoring library's
    code; precision asks once per passage, taken as 5."""


METRICS: Mapping[MetricName, MetricInfo] = {
    info.name: info
    for info in (
        MetricInfo(
            MetricName.FAITHFULNESS,
            MetricGroup.ANSWER,
            needs_answer=True,
            needs_contexts=True,
            needs_expected_answer=False,
            needs_judge=True,
            needs_embedding=False,
            judge_calls=2,
        ),
        MetricInfo(
            MetricName.ANSWER_RELEVANCY,
            MetricGroup.ANSWER,
            needs_answer=True,
            needs_contexts=False,
            needs_expected_answer=False,
            needs_judge=True,
            needs_embedding=True,
            judge_calls=3,
        ),
        MetricInfo(
            MetricName.ANSWER_CORRECTNESS,
            MetricGroup.ANSWER,
            needs_answer=True,
            needs_contexts=False,
            needs_expected_answer=True,
            needs_judge=True,
            needs_embedding=True,
            judge_calls=3,
        ),
        MetricInfo(
            MetricName.SEMANTIC_SIMILARITY,
            MetricGroup.ANSWER,
            needs_answer=True,
            needs_contexts=False,
            needs_expected_answer=True,
            needs_judge=False,
            needs_embedding=True,
        ),
        MetricInfo(
            MetricName.CONTEXT_PRECISION,
            MetricGroup.RETRIEVAL,
            needs_answer=False,
            needs_contexts=True,
            needs_expected_answer=True,
            needs_judge=True,
            needs_embedding=False,
            judge_calls=5,
        ),
        MetricInfo(
            MetricName.CONTEXT_RECALL,
            MetricGroup.RETRIEVAL,
            needs_answer=False,
            needs_contexts=True,
            needs_expected_answer=True,
            needs_judge=True,
            needs_embedding=False,
            judge_calls=1,
        ),
        MetricInfo(
            MetricName.CONTEXT_RELEVANCE,
            MetricGroup.RETRIEVAL,
            needs_answer=False,
            needs_contexts=True,
            needs_expected_answer=False,
            needs_judge=True,
            needs_embedding=False,
            judge_calls=2,
        ),
    )
}
"""Every metric the slice knows, in display order, with what it needs."""


@dataclass(frozen=True, slots=True)
class MetricProblem:
    metric: MetricName
    problem: ScoreProblem
    error_kind: ProviderErrorKind | None = None
    """Set for `judge_failed` and `embedding_failed`: the provider error category."""


@dataclass(frozen=True, slots=True)
class Verdict:
    """Whether an answer meets one criterion written by the admin (spec P7-10)."""

    criterion: int | None
    """Index into the shared criteria; None is the question's own."""
    passed: bool | None
    """None when it could not be judged, which `problem` explains. Never counted as a fail."""
    reason: str = ""
    problem: ScoreProblem | None = None


@dataclass(frozen=True, slots=True)
class RowScore:
    scores: dict[MetricName, float]
    """Values from 0 to 1, in the requested metric order. A metric with a problem is absent."""
    problems: tuple[MetricProblem, ...] = ()
    verdicts: tuple[Verdict, ...] = ()
    """The shared criteria in order, then the question's own."""


@dataclass(frozen=True, slots=True)
class JudgeUsage:
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True, slots=True)
class ScoringResult:
    rows: list[RowScore]
    """One per input row, in input order."""
    judge_usage: JudgeUsage = field(default_factory=JudgeUsage)
    """Embedding usage is recorded by the embeddings slice, as for every other embedding call."""


@dataclass(frozen=True, slots=True)
class JudgeModel:
    """The judge as the adapter receives it: a provider plugin name, a model id, and credentials."""

    provider: str
    model: str
    credentials: Mapping[str, str]


# ---------- errors ----------


class InvalidEvaluationRequestError(Exception):
    """The request cannot be scored; raised before any provider call."""

    def __init__(
        self,
        code: Literal[
            "unknown_metric", "no_metrics", "judge_not_configured", "embedding_required", "embedding_not_ready"
        ],
        message: str,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ScoringCallError(Exception):
    """A judge or embedding call failed. `retryable` marks timeouts, rate limits, and server errors."""

    def __init__(self, source: Literal["judge", "embedding"], kind: ProviderErrorKind, *, retryable: bool) -> None:
        super().__init__(f"{source} call failed: {kind}")
        self.source = source
        self.kind = kind
        self.retryable = retryable


# ---------- ports ----------


class TextEmbedder(Protocol):
    """Embeds with one workspace's chosen embedding model. Raises `ScoringCallError`."""

    def embed(self, text: str) -> Vector: ...


class Scorer(Protocol):
    """The evaluation port: scores rows with a scoring library.

    Precondition: the service has checked the metrics and supplies a judge when a metric or a criterion
    needs one and an embedder when a metric needs one. Postcondition: one `RowScore` per row; a failed or
    skipped metric is a `MetricProblem` on its row, and a criterion that could not be judged is a `Verdict`
    with a problem, never an exception.
    """

    def score(
        self,
        rows: Sequence[EvaluationRow],
        metrics: Sequence[MetricName],
        judge: JudgeModel | None,
        embedder: TextEmbedder | None,
        criteria: Sequence[str] = (),
    ) -> ScoringResult: ...


class JudgeCredentials(Protocol):
    def get(self, workspace_id: WorkspaceId, provider: str) -> Mapping[str, str] | None:
        """The provider's saved credentials, or None when it has none."""
        ...
