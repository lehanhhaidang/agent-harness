"""What the scores of an evaluation say: the mean of each metric, and which of two variants did better."""

from collections.abc import Sequence
from dataclasses import dataclass

from enums.evaluation import AnswerStatus, MetricName
from services.evaluation.run_contracts import MAX_VARIANTS, StoredAnswer

SAME_WITHIN = 0.01
"""Scores closer than this count as the same."""


@dataclass(frozen=True, slots=True)
class MetricMean:
    metric: MetricName
    mean: float | None
    """None when no answer has this score."""
    scored: int


@dataclass(frozen=True, slots=True)
class VariantSummary:
    means: tuple[MetricMean, ...]
    answered: int
    failed: int
    input_tokens: int
    output_tokens: int
    mean_latency_ms: int | None


@dataclass(frozen=True, slots=True)
class MetricComparison:
    """The second variant against the first, only over questions where both have the score."""

    metric: MetricName
    compared: int
    difference: float | None
    """Mean of second minus first; None when nothing can be compared."""
    better: int
    worse: int
    same: int


@dataclass(frozen=True, slots=True)
class EvaluationSummary:
    variants: tuple[VariantSummary, ...]
    comparison: tuple[MetricComparison, ...]
    """Empty for a single variant."""


def summarize(answers: Sequence[StoredAnswer], metrics: Sequence[MetricName], variants: int) -> EvaluationSummary:
    return EvaluationSummary(
        variants=tuple(_variant([a for a in answers if a.variant == index], metrics) for index in range(variants)),
        comparison=tuple(_compare(answers, metric) for metric in metrics) if variants == MAX_VARIANTS else (),
    )


def _variant(answers: Sequence[StoredAnswer], metrics: Sequence[MetricName]) -> VariantSummary:
    done = [a.result for a in answers if a.status is AnswerStatus.DONE]
    means = []
    for metric in metrics:
        values = [r.scores[metric] for r in done if r.scores and metric in r.scores]
        means.append(MetricMean(metric, sum(values) / len(values) if values else None, len(values)))
    return VariantSummary(
        means=tuple(means),
        answered=len(done),
        failed=sum(a.status is AnswerStatus.FAILED for a in answers),
        input_tokens=sum(a.result.input_tokens for a in answers),
        output_tokens=sum(a.result.output_tokens for a in answers),
        mean_latency_ms=sum(r.latency_ms for r in done) // len(done) if done else None,
    )


def _compare(answers: Sequence[StoredAnswer], metric: MetricName) -> MetricComparison:
    scores: dict[int, dict[int, float]] = {}
    for answer in answers:
        if answer.result.scores and metric in answer.result.scores:
            scores.setdefault(answer.position, {})[answer.variant] = answer.result.scores[metric]
    differences = [pair[1] - pair[0] for pair in scores.values() if len(pair) == MAX_VARIANTS]
    better = sum(d >= SAME_WITHIN for d in differences)
    worse = sum(d <= -SAME_WITHIN for d in differences)
    return MetricComparison(
        metric=metric,
        compared=len(differences),
        difference=sum(differences) / len(differences) if differences else None,
        better=better,
        worse=worse,
        same=len(differences) - better - worse,
    )
