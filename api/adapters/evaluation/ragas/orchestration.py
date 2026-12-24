"""Score rows with metric objects: bounded concurrency, a timeout per call, and retries (specs P7-01 and P7-10).

Library-free, so it is tested with fake metrics. A metric is anything with `ascore(**fields)` returning
an object with a `value`; Ragas collections metrics fit.

Invariants:
- One `RowScore` per row, in input order; each row's scores keep the requested metric order.
- A metric whose row lacks a needed field is skipped without a call, so no judge sees empty evidence.
- Only retryable failures (timeouts, rate limits, server errors) are retried; a metric that still fails
  becomes a problem on its row and never fails the other metrics.
- Metrics and criteria share one concurrency limit and one retry policy.
"""

import asyncio
import json
import logging
import math
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Protocol

from enums.evaluation import MetricName, ScoreProblem
from enums.providers import ProviderErrorKind
from services.evaluation.contracts import (
    METRICS,
    EvaluationRow,
    MetricProblem,
    RowScore,
    ScoringCallError,
    Verdict,
)

logger = logging.getLogger(__name__)

PASS, FAIL = "pass", "fail"

FIELDS: Mapping[MetricName, tuple[str, ...]] = {
    MetricName.FAITHFULNESS: ("user_input", "response", "retrieved_contexts"),
    MetricName.ANSWER_RELEVANCY: ("user_input", "response"),
    MetricName.ANSWER_CORRECTNESS: ("user_input", "response", "reference"),
    MetricName.SEMANTIC_SIMILARITY: ("reference", "response"),
    MetricName.CONTEXT_PRECISION: ("user_input", "reference", "retrieved_contexts"),
    MetricName.CONTEXT_RECALL: ("user_input", "retrieved_contexts", "reference"),
    MetricName.CONTEXT_RELEVANCE: ("user_input", "retrieved_contexts"),
}
"""The keyword arguments each metric's `ascore` takes."""

call_failures: ContextVar[list[ScoringCallError] | None] = ContextVar("evaluation_call_failures", default=None)
"""Failures of judge and embedding calls during the current metric call.

Some metrics catch every exception and return NaN; the wrappers record failures here so a NaN caused
by a provider error is reported as that error, not as `no_score`.
"""


class Metric(Protocol):
    @property
    def ascore(self) -> Callable[..., Awaitable[Any]]:
        """Takes the keyword arguments named in `FIELDS`; returns an object with a `value`."""
        ...


@dataclass(frozen=True, slots=True)
class Criteria:
    """What the admin wants checked, and the metric that checks it."""

    shared: Sequence[str] = ()
    metric: Metric | None = None
    """Takes `case`, the JSON of one answer and one criterion; its value is `PASS` or `FAIL`, with a `reason`. None
    when there is no judge, and then no criterion is checked."""


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    timeout_seconds: float
    backoff_seconds: tuple[float, ...] = (1.0, 2.0, 4.0)
    """Waits before each retry; its length is the number of retries."""


Sleep = Callable[[float], Awaitable[None]]


async def score_rows(
    rows: Sequence[EvaluationRow],
    metrics: Mapping[MetricName, Metric],
    *,
    max_concurrency: int,
    policy: RetryPolicy,
    criteria: Criteria = Criteria(),
) -> list[RowScore]:
    semaphore = asyncio.Semaphore(max_concurrency)

    async def one(row: EvaluationRow, name: MetricName) -> float | MetricProblem:
        missing = _missing(row, name)
        if missing is not None:
            return MetricProblem(name, missing)
        async with semaphore:
            return await _score(metrics[name], _fields(row, name), name, policy)

    async def judge(metric: Metric, row: EvaluationRow, criterion: int | None, text: str) -> Verdict:
        async with semaphore:
            return await _judge(metric, criterion, _case(row, text), policy)

    async def judge_row(row: EvaluationRow) -> tuple[Verdict, ...]:
        if criteria.metric is None:
            return ()
        wanted: list[tuple[int | None, str]] = list(enumerate(criteria.shared))
        if row.criterion:
            wanted.append((None, row.criterion))
        return tuple(await asyncio.gather(*(judge(criteria.metric, row, key, text) for key, text in wanted)))

    names = list(metrics)
    outcomes, verdicts = await asyncio.gather(
        asyncio.gather(*(one(row, name) for row in rows for name in names)),
        asyncio.gather(*(judge_row(row) for row in rows)),
    )
    results: list[RowScore] = []
    for index in range(len(rows)):
        scores: dict[MetricName, float] = {}
        problems: list[MetricProblem] = []
        for name, outcome in zip(names, outcomes[index * len(names) : (index + 1) * len(names)], strict=True):
            if isinstance(outcome, MetricProblem):
                problems.append(outcome)
            else:
                scores[name] = outcome
        results.append(RowScore(scores=scores, problems=tuple(problems), verdicts=verdicts[index]))
    return results


async def _score(
    metric: Metric, fields: dict[str, Any], name: MetricName, policy: RetryPolicy
) -> float | MetricProblem:
    outcome = await _call_with_retries(lambda: metric.ascore(**fields), _finite, name, policy)
    if outcome is None:
        return MetricProblem(name, ScoreProblem.NO_SCORE)
    return MetricProblem(name, _problem(outcome), outcome.kind) if isinstance(outcome, ScoringCallError) else outcome


async def _judge(metric: Metric, criterion: int | None, case: str, policy: RetryPolicy) -> Verdict:
    outcome = await _call_with_retries(lambda: metric.ascore(case=case), _decision, "criterion", policy)
    if outcome is None:
        return Verdict(criterion, None, problem=ScoreProblem.NO_SCORE)
    if isinstance(outcome, ScoringCallError):
        return Verdict(criterion, None, problem=_problem(outcome))
    passed, reason = outcome
    return Verdict(criterion, passed, reason)


async def _call_with_retries[T](
    call: Callable[[], Awaitable[Any]], read: Callable[[Any], T | None], label: str, policy: RetryPolicy
) -> T | ScoringCallError | None:
    """What `read` finds in the result. None: the library answered without a usable value."""
    for attempt in range(len(policy.backoff_seconds) + 1):
        failures: list[ScoringCallError] = []
        token = call_failures.set(failures)
        try:
            value = read(await asyncio.wait_for(call(), timeout=policy.timeout_seconds))
            if value is not None or not failures:
                return value
            error = failures[-1]
        except ScoringCallError as raised:
            error = raised
        except TimeoutError:
            error = ScoringCallError("judge", ProviderErrorKind.UNAVAILABLE, retryable=True)
        except Exception:
            logger.exception("Scoring %s failed unexpectedly", label)
            return ScoringCallError("judge", ProviderErrorKind.UNAVAILABLE, retryable=False)
        finally:
            call_failures.reset(token)
        if not error.retryable or attempt == len(policy.backoff_seconds):
            return error
        await asyncio.sleep(policy.backoff_seconds[attempt])
    raise AssertionError("the retry loop always returns")


def _finite(result: Any) -> float | None:
    value = float(result.value)
    return value if math.isfinite(value) else None


def _decision(result: Any) -> tuple[bool, str] | None:
    if result.value not in {PASS, FAIL}:
        return None
    return result.value == PASS, (result.reason or "").replace("\x00", "").strip()


def _problem(error: ScoringCallError) -> ScoreProblem:
    return ScoreProblem.EMBEDDING_FAILED if error.source == "embedding" else ScoreProblem.JUDGE_FAILED


def _case(row: EvaluationRow, criterion: str) -> str:
    case: dict[str, Any] = {"criterion": criterion, "question": row.question, "answer": row.answer}
    if row.expected_answer:
        case["expected_answer"] = row.expected_answer
    case["tools_called"] = [*row.tools]
    return json.dumps(case, ensure_ascii=False, indent=2)


def _missing(row: EvaluationRow, name: MetricName) -> ScoreProblem | None:
    info = METRICS[name]
    if info.needs_contexts and not any(context.strip() for context in row.contexts):
        return ScoreProblem.MISSING_CONTEXTS
    if info.needs_expected_answer and not (row.expected_answer or "").strip():
        return ScoreProblem.MISSING_EXPECTED_ANSWER
    return None


def _fields(row: EvaluationRow, name: MetricName) -> dict[str, Any]:
    available: dict[str, Any] = {
        "user_input": row.question,
        "response": row.answer,
        "reference": row.expected_answer or "",
        "retrieved_contexts": [context for context in row.contexts if context.strip()],
    }
    return {field: available[field] for field in FIELDS[name]}
