"""Means per variant and the comparison of two variants (spec P7-02, item 6)."""

from uuid import uuid4

import pytest

from enums.evaluation import AnswerStatus, MetricName, ScoreProblem
from services.evaluation.contracts import Verdict
from services.evaluation.run_contracts import AnswerId, AnswerResult, StoredAnswer
from services.evaluation.summary import VerdictComparison, VerdictCount, summarize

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

    summary = summarize(answers, [METRIC], 0, 2)

    first, second = summary.variants
    assert (first.means[0].scored, second.means[0].scored) == (4, 3)
    assert first.means[0].mean == pytest.approx(0.525)
    assert (second.answered, second.failed, second.input_tokens) == (3, 1, 40)
    [compared] = summary.comparison
    assert (compared.compared, compared.better, compared.worse, compared.same) == (3, 1, 1, 1)
    assert compared.difference == pytest.approx((0.4 - 0.2 + 0.005) / 3)


def test_one_variant_without_scores_has_no_mean_and_no_comparison() -> None:
    summary = summarize([answer(1, 0, None)], [METRIC], 0, 1)

    assert (summary.variants[0].means[0].mean, summary.comparison) == (None, ())


def judged(position: int, variant: int, *passed: bool | None, own: bool | None = None) -> StoredAnswer:
    """`passed` for each shared criterion, `own` for the question's; None could not be judged."""
    verdicts = [
        Verdict(index, value, problem=None if value is not None else ScoreProblem.JUDGE_FAILED)
        for index, value in enumerate(passed)
    ]
    if own is not None:
        verdicts.append(Verdict(None, own))
    return StoredAnswer(
        id=AnswerId(uuid4()),
        position=position,
        variant=variant,
        question="",
        expected_answer=None,
        status=AnswerStatus.DONE,
        result=AnswerResult(verdicts=tuple(verdicts)),
        criterion="Mentions the price." if own is not None else None,
    )


def test_only_questions_judged_for_both_variants_count_in_the_comparison() -> None:
    answers = [
        judged(1, 0, False, own=True),
        judged(1, 1, True, own=True),
        judged(2, 0, True),
        judged(2, 1, False),
        judged(3, 0, True),
        judged(3, 1, True),
        judged(4, 0, True),
        judged(4, 1, None),
    ]

    summary = summarize(answers, [], 1, 2)

    first, second = summary.variants
    assert first.verdicts == (VerdictCount(0, passed=3, judged=4), VerdictCount(None, passed=1, judged=1))
    assert second.verdicts == (VerdictCount(0, passed=2, judged=3), VerdictCount(None, passed=1, judged=1))
    assert summary.criteria_comparison == (
        VerdictComparison(0, compared=3, better=1, worse=1, same=1),
        VerdictComparison(None, compared=1, better=0, worse=0, same=1),
    )
    # An answer that could not be judged is no fail.
    assert summary.failed_criteria == 2
