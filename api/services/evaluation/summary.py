"""What an evaluation found: the mean of each metric, how many answers met each criterion, and which of two
variants did better."""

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
class VerdictCount:
    criterion: int | None
    """Index into the shared criteria; None sums the criteria of single questions."""
    passed: int
    judged: int


@dataclass(frozen=True, slots=True)
class VariantSummary:
    means: tuple[MetricMean, ...]
    verdicts: tuple[VerdictCount, ...]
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
class VerdictComparison:
    """The second variant against the first, only over questions judged for both."""

    criterion: int | None
    compared: int
    better: int
    """Only the second passed."""
    worse: int
    """Only the first passed."""
    same: int


@dataclass(frozen=True, slots=True)
class EvaluationSummary:
    variants: tuple[VariantSummary, ...]
    comparison: tuple[MetricComparison, ...]
    """Empty for a single variant."""
    criteria_comparison: tuple[VerdictComparison, ...]
    """Empty for a single variant."""
    failed_criteria: int
    """Questions where an answer failed a criterion."""


def summarize(
    answers: Sequence[StoredAnswer], metrics: Sequence[MetricName], criteria: int, variants: int
) -> EvaluationSummary:
    """`criteria` is the number of shared ones."""
    keys: list[int | None] = [*range(criteria)]
    if any(a.criterion for a in answers):
        keys.append(None)
    compares = variants == MAX_VARIANTS
    return EvaluationSummary(
        variants=tuple(
            _variant([a for a in answers if a.variant == index], metrics, keys) for index in range(variants)
        ),
        comparison=tuple(_compare(answers, metric) for metric in metrics) if compares else (),
        criteria_comparison=tuple(_compare_verdicts(answers, key) for key in keys) if compares else (),
        failed_criteria=len({a.position for a in answers if any(v.passed is False for v in a.result.verdicts)}),
    )


def _variant(
    answers: Sequence[StoredAnswer], metrics: Sequence[MetricName], criteria: Sequence[int | None]
) -> VariantSummary:
    done = [a.result for a in answers if a.status is AnswerStatus.DONE]
    verdicts = [v for r in done for v in r.verdicts if v.passed is not None]
    means = []
    for metric in metrics:
        values = [r.scores[metric] for r in done if r.scores and metric in r.scores]
        means.append(MetricMean(metric, sum(values) / len(values) if values else None, len(values)))
    return VariantSummary(
        means=tuple(means),
        verdicts=tuple(
            VerdictCount(
                key,
                passed=sum(v.criterion == key and v.passed is True for v in verdicts),
                judged=sum(v.criterion == key for v in verdicts),
            )
            for key in criteria
        ),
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


def _compare_verdicts(answers: Sequence[StoredAnswer], criterion: int | None) -> VerdictComparison:
    found: dict[int, dict[int, bool]] = {}
    for answer in answers:
        for verdict in answer.result.verdicts:
            if verdict.criterion == criterion and verdict.passed is not None:
                found.setdefault(answer.position, {})[answer.variant] = verdict.passed
    pairs = [(pair[0], pair[1]) for pair in found.values() if len(pair) == MAX_VARIANTS]
    return VerdictComparison(
        criterion=criterion,
        compared=len(pairs),
        better=sum(second and not first for first, second in pairs),
        worse=sum(first and not second for first, second in pairs),
        same=sum(first == second for first, second in pairs),
    )
