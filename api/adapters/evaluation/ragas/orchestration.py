"""Score rows with metric objects: bounded concurrency, a timeout per call, and retries (spec P7-01).

Library-free, so it is tested with fake metrics. A metric is anything with `ascore(**fields)` returning
an object with a `value`; Ragas collections metrics fit.

Invariants:
- One `RowScore` per row, in input order; each row's scores keep the requested metric order.
- A metric whose row lacks a needed field is skipped without a call, so no judge sees empty evidence.
- Only retryable failures (timeouts, rate limits, server errors) are retried; a metric that still fails
  becomes a problem on its row and never fails the other metrics.
"""

import asyncio
import logging
import math
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Protocol

from enums.evaluation import MetricName, ScoreProblem
from enums.providers import ProviderErrorKind
from services.evaluation.contracts import METRICS, EvaluationRow, MetricProblem, RowScore, ScoringCallError

logger = logging.getLogger(__name__)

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
    sleep: Sleep = asyncio.sleep,
) -> list[RowScore]:
    semaphore = asyncio.Semaphore(max_concurrency)

    async def one(row: EvaluationRow, name: MetricName) -> float | MetricProblem:
        missing = _missing(row, name)
        if missing is not None:
            return MetricProblem(name, missing)
        async with semaphore:
            return await _score_with_retries(metrics[name], _fields(row, name), name, policy, sleep)

    names = list(metrics)
    outcomes = await asyncio.gather(*(one(row, name) for row in rows for name in names))
    results: list[RowScore] = []
    for index in range(len(rows)):
        scores: dict[MetricName, float] = {}
        problems: list[MetricProblem] = []
        for name, outcome in zip(names, outcomes[index * len(names) : (index + 1) * len(names)], strict=True):
            if isinstance(outcome, MetricProblem):
                problems.append(outcome)
            else:
                scores[name] = outcome
        results.append(RowScore(scores=scores, problems=tuple(problems)))
    return results


async def _score_with_retries(
    metric: Metric, fields: dict[str, Any], name: MetricName, policy: RetryPolicy, sleep: Sleep
) -> float | MetricProblem:
    for attempt in range(len(policy.backoff_seconds) + 1):
        failures: list[ScoringCallError] = []
        token = call_failures.set(failures)
        try:
            result = await asyncio.wait_for(metric.ascore(**fields), timeout=policy.timeout_seconds)
            value = float(result.value)
            if math.isfinite(value):
                return value
            if not failures:
                return MetricProblem(name, ScoreProblem.NO_SCORE)
            error = failures[-1]
        except ScoringCallError as raised:
            error = raised
        except TimeoutError:
            error = ScoringCallError("judge", ProviderErrorKind.UNAVAILABLE, retryable=True)
        except Exception:
            logger.exception("Metric %s failed unexpectedly", name)
            return MetricProblem(name, ScoreProblem.JUDGE_FAILED, ProviderErrorKind.UNAVAILABLE)
        finally:
            call_failures.reset(token)
        if not error.retryable or attempt == len(policy.backoff_seconds):
            return _problem(name, error)
        await sleep(policy.backoff_seconds[attempt])
    raise AssertionError("the retry loop always returns")


def _problem(name: MetricName, error: ScoringCallError) -> MetricProblem:
    problem = ScoreProblem.EMBEDDING_FAILED if error.source == "embedding" else ScoreProblem.JUDGE_FAILED
    return MetricProblem(name, problem, error.kind)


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
