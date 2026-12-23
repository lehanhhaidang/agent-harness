"""Means per variant and the comparison of two variants (spec P7-02, item 6)."""

from uuid import uuid4

import pytest

from enums.evaluation import AnswerStatus, MetricName
from services.evaluation.run_contracts import AnswerId, AnswerResult, StoredAnswer
from services.evaluation.summary import summarize

METRIC = MetricName.ANSWER_CORRECTNESS


def answer(position: int, variant: int, score: float | None, *, failed: bool = False) -> StoredAnswer:
    result = AnswerResult(
        scores={METRIC: score} if score is not None else {},
        error_code="rate_limited" if failed else None,
        input_tokens=10,
        latency_ms=100,
    )
    status = AnswerStatus.FAILED if failed else AnswerStatus.DONE
    return StoredAnswer(AnswerId(uuid4()), position, variant, "", None, status, result)


def test_only_questions_scored_for_both_variants_are_compared() -> None:
    answers = [
        answer(1, 0, 0.5),
        answer(1, 1, 0.9),
        answer(2, 0, 0.8),
        answer(2, 1, 0.6),
        answer(3, 0, 0.7),
        answer(3, 1, 0.705),
        answer(4, 0, 0.1),
        answer(4, 1, None, failed=True),
    ]

    summary = summarize(answers, [METRIC], 2)

    first, second = summary.variants
    assert (first.means[0].scored, second.means[0].scored) == (4, 3)
    assert first.means[0].mean == pytest.approx(0.525)
    assert (second.answered, second.failed, second.input_tokens) == (3, 1, 40)
    [compared] = summary.comparison
    assert (compared.compared, compared.better, compared.worse, compared.same) == (3, 1, 1, 1)
    assert compared.difference == pytest.approx((0.4 - 0.2 + 0.005) / 3)


def test_one_variant_without_scores_has_no_mean_and_no_comparison() -> None:
    summary = summarize([answer(1, 0, None)], [METRIC], 1)

    assert (summary.variants[0].means[0].mean, summary.comparison) == (None, ())
