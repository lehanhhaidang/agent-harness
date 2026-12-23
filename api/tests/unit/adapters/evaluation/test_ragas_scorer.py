"""The Ragas scorer end to end on real Ragas metrics with fake models. No network."""

import asyncio
import math
import os

import pytest
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import Model
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from adapters.evaluation.ragas.orchestration import RetryPolicy
from adapters.evaluation.ragas.scorer import DO_NOT_TRACK, RagasScorer
from enums.evaluation import MetricName, ScoreProblem
from enums.providers import ProviderErrorKind
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.evaluation.contracts import EvaluationRow, JudgeModel, MetricProblem, ScoringCallError, Vector

JUDGE = JudgeModel("openai", "judge", {"api_key": "k"})
ROW = EvaluationRow(
    question="What color is the sky?",
    answer="The sky is blue.",
    contexts=("The sky is blue on a clear day.",),
    expected_answer="Blue.",
)
POLICY = RetryPolicy(timeout_seconds=10, backoff_seconds=(0.0,))


def scorer(model: Model) -> RagasScorer:
    def factory(provider: str, model_id: str, credentials: dict[str, str], http_client: object) -> Model:
        assert (provider, model_id, credentials) == ("openai", "judge", {"api_key": "k"})
        return model

    return RagasScorer(factory, GuardedOutboundHttp(OutboundPolicy()), max_concurrency=4, policy=POLICY)


class SameVector:
    def embed(self, text: str) -> Vector:
        return (1.0, 0.0)


def failing(status: int) -> FunctionModel:
    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        raise ModelHTTPError(status_code=status, model_name="judge")

    return FunctionModel(respond)


def test_scores_judge_metrics_through_our_model_and_counts_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(DO_NOT_TRACK, raising=False)

    result = scorer(TestModel()).score([ROW], [MetricName.FAITHFULNESS, MetricName.CONTEXT_RECALL], JUDGE, None)

    # TestModel answers every schema with placeholder data, so the verdicts are all "no".
    assert result.rows[0].scores == {MetricName.FAITHFULNESS: 0.0, MetricName.CONTEXT_RECALL: 0.0}
    assert result.rows[0].problems == ()
    assert result.judge_usage.requests == 3
    assert result.judge_usage.input_tokens > 0
    assert os.environ[DO_NOT_TRACK] == "true"


def test_semantic_similarity_uses_the_embedder_and_no_judge() -> None:
    result = scorer(TestModel()).score([ROW], [MetricName.SEMANTIC_SIMILARITY], None, SameVector())

    assert math.isclose(result.rows[0].scores[MetricName.SEMANTIC_SIMILARITY], 1.0)
    assert result.judge_usage.requests == 0


class LoopingEmbedder:
    """Starts its own event loop for each call, as the workspace embedder does."""

    def embed(self, text: str) -> Vector:
        async def call() -> Vector:
            return (1.0, 0.0) if text == ROW.answer else (0.6, 0.8)

        return asyncio.run(call())


def test_semantic_similarity_works_with_an_embedder_that_runs_its_own_loop() -> None:
    result = scorer(TestModel()).score([ROW], [MetricName.SEMANTIC_SIMILARITY], None, LoopingEmbedder())

    assert result.rows[0].problems == ()
    assert math.isclose(result.rows[0].scores[MetricName.SEMANTIC_SIMILARITY], 0.6)


class RefusedEmbedder:
    def embed(self, text: str) -> Vector:
        raise ScoringCallError("embedding", ProviderErrorKind.AUTH, retryable=False)


def test_a_failing_embedder_is_reported_as_an_embedding_problem() -> None:
    result = scorer(TestModel()).score([ROW], [MetricName.SEMANTIC_SIMILARITY], None, RefusedEmbedder())

    assert result.rows[0].problems == (
        MetricProblem(MetricName.SEMANTIC_SIMILARITY, ScoreProblem.EMBEDDING_FAILED, ProviderErrorKind.AUTH),
    )


def test_a_failing_judge_is_reported_per_metric() -> None:
    result = scorer(failing(401)).score([ROW], [MetricName.FAITHFULNESS], JUDGE, None)

    assert result.rows[0].problems == (
        MetricProblem(MetricName.FAITHFULNESS, ScoreProblem.JUDGE_FAILED, ProviderErrorKind.AUTH),
    )


def test_a_judge_error_swallowed_by_ragas_is_still_reported() -> None:
    # ContextRelevance catches every judge exception and returns NaN.
    result = scorer(failing(429)).score([ROW], [MetricName.CONTEXT_RELEVANCE], JUDGE, None)

    assert result.rows[0].problems == (
        MetricProblem(MetricName.CONTEXT_RELEVANCE, ScoreProblem.JUDGE_FAILED, ProviderErrorKind.RATE_LIMIT),
    )
