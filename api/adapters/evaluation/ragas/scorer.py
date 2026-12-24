"""The `Scorer` port on Ragas (specs P7-01 and P7-10).

Safe to import anywhere: Ragas loads only when `score` runs, which happens in worker code. A fresh
guarded HTTP client is opened for each call and closed with it, as the chat runner does.
"""

import asyncio
import os
from collections.abc import Sequence
from importlib import import_module
from types import ModuleType

from adapters.agent_runtime.pydantic_ai_runner import ModelFactory
from adapters.evaluation.model_calls import UsageCounter
from adapters.evaluation.ragas.orchestration import Criteria, RetryPolicy, score_rows
from enums.evaluation import MetricName
from libs.outbound_http import OutboundHttp
from services.evaluation.contracts import EvaluationRow, JudgeModel, ScoringResult, TextEmbedder

DO_NOT_TRACK = "RAGAS_DO_NOT_TRACK"
"""Ragas sends usage analytics unless this is "true". A self-hosted install sends nothing."""


def load_wrappers() -> ModuleType:
    os.environ[DO_NOT_TRACK] = "true"
    return import_module("adapters.evaluation.ragas.wrappers")


class RagasScorer:
    def __init__(
        self,
        model_factory: ModelFactory,
        outbound: OutboundHttp,
        *,
        max_concurrency: int,
        policy: RetryPolicy,
    ) -> None:
        self._model_factory = model_factory
        self._outbound = outbound
        self._max_concurrency = max_concurrency
        self._policy = policy

    def score(
        self,
        rows: Sequence[EvaluationRow],
        metrics: Sequence[MetricName],
        judge: JudgeModel | None,
        embedder: TextEmbedder | None,
        criteria: Sequence[str] = (),
    ) -> ScoringResult:
        return asyncio.run(self._score(rows, metrics, judge, embedder, criteria))

    async def _score(
        self,
        rows: Sequence[EvaluationRow],
        metrics: Sequence[MetricName],
        judge: JudgeModel | None,
        embedder: TextEmbedder | None,
        criteria: Sequence[str],
    ) -> ScoringResult:
        wrappers = load_wrappers()
        usage = UsageCounter()
        async with self._outbound.async_client() as http_client:
            judge_llm = None
            if judge is not None:
                model = self._model_factory(judge.provider, judge.model, dict(judge.credentials), http_client)
                judge_llm = wrappers.RagasJudge(model, usage)
            embedding = wrappers.RagasEmbedding(embedder) if embedder is not None else None
            built = wrappers.build_metrics(metrics, wrappers.Models(judge_llm, embedding))
            scored = await score_rows(
                rows,
                built,
                max_concurrency=self._max_concurrency,
                policy=self._policy,
                criteria=Criteria(criteria, wrappers.CriterionMetric(judge_llm) if judge_llm else None),
            )
        return ScoringResult(rows=scored, judge_usage=usage.snapshot())
