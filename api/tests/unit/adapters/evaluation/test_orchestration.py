"""Scoring orchestration with fake metrics: skips, retries, failures, NaN, and order. No library, no network."""

import asyncio
import json
from dataclasses import dataclass, field, replace
from typing import Any

from adapters.evaluation.ragas.orchestration import Criteria, RetryPolicy, call_failures, score_rows
from enums.evaluation import MetricName, ScoreProblem
from enums.providers import ProviderErrorKind
from services.evaluation.contracts import EvaluationRow, MetricProblem, ScoringCallError, Verdict

POLICY = RetryPolicy(timeout_seconds=5, backoff_seconds=(0.0, 0.0))
FULL = EvaluationRow(question="Q?", answer="A.", contexts=("C.",), expected_answer="E.")


@dataclass
class Result:
    value: float


@dataclass
class FakeMetric:
    """Returns the next outcome on each call: a float, or an exception to raise, or ("record", error)."""

    outcomes: list[Any] = field(default_factory=lambda: [0.5])
    calls: list[dict[str, Any]] = field(default_factory=list)

    async def ascore(self, **kwargs: Any) -> Result:
        self.calls.append(kwargs)
        outcome = self.outcomes[min(len(self.calls), len(self.outcomes)) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, tuple):
            failures = call_failures.get()
            assert failures is not None
            failures.append(outcome[1])
            return Result(float("nan"))
        return Result(outcome)


def run(rows: list[EvaluationRow], metrics: dict[MetricName, FakeMetric], **kwargs: Any) -> list:
    return asyncio.run(
        score_rows(
            rows,
            metrics,
            max_concurrency=kwargs.get("concurrency", 4),
            policy=POLICY,
            criteria=kwargs.get("criteria", Criteria()),
        )
    )


def test_scores_keep_row_and_metric_order_and_pass_the_right_fields() -> None:
    recall, faithfulness = FakeMetric([0.25]), FakeMetric([0.75])
    rows = [FULL, EvaluationRow(question="Q2", answer="A2", contexts=("C2",), expected_answer="E2")]

    result = run(rows, {MetricName.CONTEXT_RECALL: recall, MetricName.FAITHFULNESS: faithfulness})

    assert [list(r.scores.items()) for r in result] == [
        [(MetricName.CONTEXT_RECALL, 0.25), (MetricName.FAITHFULNESS, 0.75)]
    ] * 2
    assert recall.calls[0] == {"user_input": "Q?", "retrieved_contexts": ["C."], "reference": "E."}
    assert faithfulness.calls[0] == {"user_input": "Q?", "response": "A.", "retrieved_contexts": ["C."]}


def test_missing_fields_skip_only_that_metric_without_a_call() -> None:
    faithfulness, relevancy, recall = FakeMetric(), FakeMetric([0.9]), FakeMetric()
    row = EvaluationRow(question="Q?", answer="A.", contexts=("  ",))

    [result] = run(
        [row],
        {
            MetricName.FAITHFULNESS: faithfulness,
            MetricName.ANSWER_RELEVANCY: relevancy,
            MetricName.CONTEXT_RECALL: recall,
        },
    )

    assert result.scores == {MetricName.ANSWER_RELEVANCY: 0.9}
    assert result.problems == (
        MetricProblem(MetricName.FAITHFULNESS, ScoreProblem.MISSING_CONTEXTS),
        MetricProblem(MetricName.CONTEXT_RECALL, ScoreProblem.MISSING_CONTEXTS),
    )
    assert faithfulness.calls == []
    assert recall.calls == []


def test_missing_expected_answer_is_its_own_problem() -> None:
    row = EvaluationRow(question="Q?", answer="A.", contexts=("C.",))

    [result] = run([row], {MetricName.CONTEXT_RECALL: FakeMetric()})

    assert result.problems == (MetricProblem(MetricName.CONTEXT_RECALL, ScoreProblem.MISSING_EXPECTED_ANSWER),)


def test_retryable_failures_are_retried_then_succeed() -> None:
    limited = ScoringCallError("judge", ProviderErrorKind.RATE_LIMIT, retryable=True)
    metric = FakeMetric([limited, limited, 0.6])

    [result] = run([FULL], {MetricName.FAITHFULNESS: metric})

    assert result.scores == {MetricName.FAITHFULNESS: 0.6}
    assert len(metric.calls) == 3


def test_retryable_failures_give_up_after_the_last_retry() -> None:
    metric = FakeMetric([ScoringCallError("judge", ProviderErrorKind.UNAVAILABLE, retryable=True)])

    [result] = run([FULL], {MetricName.FAITHFULNESS: metric, MetricName.CONTEXT_RELEVANCE: FakeMetric([1.0])})

    assert len(metric.calls) == 3
    assert result.scores == {MetricName.CONTEXT_RELEVANCE: 1.0}
    assert result.problems == (
        MetricProblem(MetricName.FAITHFULNESS, ScoreProblem.JUDGE_FAILED, ProviderErrorKind.UNAVAILABLE),
    )


def test_other_failures_are_not_retried() -> None:
    metric = FakeMetric([ScoringCallError("embedding", ProviderErrorKind.AUTH, retryable=False)])

    [result] = run([FULL], {MetricName.SEMANTIC_SIMILARITY: metric})

    assert len(metric.calls) == 1
    assert result.problems == (
        MetricProblem(MetricName.SEMANTIC_SIMILARITY, ScoreProblem.EMBEDDING_FAILED, ProviderErrorKind.AUTH),
    )


def test_nan_is_no_score_unless_a_call_failed_inside_the_metric() -> None:
    swallowed = ("record", ScoringCallError("judge", ProviderErrorKind.AUTH, retryable=False))

    [result] = run(
        [FULL],
        {MetricName.FAITHFULNESS: FakeMetric([float("nan")]), MetricName.CONTEXT_RELEVANCE: FakeMetric([swallowed])},
    )

    assert result.problems == (
        MetricProblem(MetricName.FAITHFULNESS, ScoreProblem.NO_SCORE),
        MetricProblem(MetricName.CONTEXT_RELEVANCE, ScoreProblem.JUDGE_FAILED, ProviderErrorKind.AUTH),
    )


def test_timeouts_count_as_retryable_judge_failures() -> None:
    class Slow:
        async def ascore(self, **kwargs: Any) -> Result:
            await asyncio.sleep(1)
            return Result(1.0)

    policy = RetryPolicy(timeout_seconds=0.01, backoff_seconds=(0.0,))
    [result] = asyncio.run(score_rows([FULL], {MetricName.FAITHFULNESS: Slow()}, max_concurrency=1, policy=policy))

    assert result.problems == (
        MetricProblem(MetricName.FAITHFULNESS, ScoreProblem.JUDGE_FAILED, ProviderErrorKind.UNAVAILABLE),
    )


def test_concurrency_is_bounded() -> None:
    active = 0
    peak = 0

    class Counting:
        async def ascore(self, **kwargs: Any) -> Result:
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.001)
            active -= 1
            return Result(1.0)

    rows = [FULL] * 10
    asyncio.run(score_rows(rows, {MetricName.FAITHFULNESS: Counting()}, max_concurrency=3, policy=POLICY))

    assert peak == 3


@dataclass
class Decision:
    value: str
    reason: str | None = "Because."


@dataclass
class FakeJudge:
    """Decides on each criterion in turn: a value, or an exception to raise."""

    outcomes: dict[str, list[Any]]
    cases: list[dict[str, Any]] = field(default_factory=list)

    async def ascore(self, case: str) -> Decision:
        self.cases.append(json.loads(case))
        outcome = self.outcomes[self.cases[-1]["criterion"]].pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return Decision(outcome)


def test_shared_criteria_come_first_then_the_question_s_own() -> None:
    judge = FakeJudge({"Polite.": ["pass", "fail"], "Names a price.": ["fail"]})
    own = replace(FULL, criterion="Names a price.", tools=("search",))
    plain = EvaluationRow(question="Q2", answer="{braces} {0}")

    result = run([own, plain], {}, criteria=Criteria(["Polite."], judge))

    assert [r.verdicts for r in result] == [
        (Verdict(0, True, "Because."), Verdict(None, False, "Because.")),
        (Verdict(0, False, "Because."),),
    ]
    assert judge.cases[0] == {
        "criterion": "Polite.",
        "question": "Q?",
        "answer": "A.",
        "expected_answer": "E.",
        "tools_called": ["search"],
    }
    assert {"criterion": "Polite.", "question": "Q2", "answer": "{braces} {0}", "tools_called": []} in judge.cases


def test_a_criterion_that_cannot_be_judged_is_no_fail_and_harms_nothing_else() -> None:
    refused = ScoringCallError("judge", ProviderErrorKind.AUTH, retryable=False)
    judge = FakeJudge({"One.": [TimeoutError(), "pass"], "Two.": [refused], "Three.": ["maybe"]})

    [row] = run([FULL], {MetricName.FAITHFULNESS: FakeMetric()}, criteria=Criteria(["One.", "Two.", "Three."], judge))

    assert row.scores == {MetricName.FAITHFULNESS: 0.5}
    assert row.verdicts == (
        Verdict(0, True, "Because."),
        Verdict(1, None, problem=ScoreProblem.JUDGE_FAILED),
        Verdict(2, None, problem=ScoreProblem.NO_SCORE),
    )
