"""Ragas-facing wrappers: our judge model and embedder in the shapes Ragas 0.4 expects.

Importing this module loads Ragas and LangChain. Only `scorer` imports it, lazily, inside worker code;
the API process never does (spec P7-01, enforced by import rules and a test).
"""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from pydantic_ai import Agent
from pydantic_ai.exceptions import AgentRunError, ModelAPIError, UnexpectedModelBehavior
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import RunUsage
from ragas.embeddings.base import BaseRagasEmbedding
from ragas.llms.base import InstructorBaseRagasLLM
from ragas.metrics import collections as ragas_metrics

from adapters.evaluation.ragas.orchestration import Metric, call_failures
from enums.evaluation import MetricName
from enums.providers import ProviderErrorKind
from libs.outbound_http import OutboundRefusedError
from providers.model.base import classify_model_error
from services.evaluation.contracts import JudgeUsage, ScoringCallError, TextEmbedder

JUDGE_SETTINGS = ModelSettings(temperature=0.0)
"""Deterministic judging, as the reference platform and Ragas' own defaults do."""
CONTEXT_RELEVANCE_ATTEMPTS = 2
"""Ragas retries this metric's judge internally (default 5); our own retries cover provider errors."""


class UsageCounter:
    """Adds up judge usage across concurrent calls (one event loop, so no lock is needed)."""

    def __init__(self) -> None:
        self.requests = 0
        self.input_tokens = 0
        self.output_tokens = 0

    def add(self, usage: RunUsage) -> None:
        self.requests += usage.requests
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens

    def snapshot(self) -> JudgeUsage:
        return JudgeUsage(self.requests, self.input_tokens, self.output_tokens)


def _record(error: ScoringCallError) -> ScoringCallError:
    failures = call_failures.get()
    if failures is not None:
        failures.append(error)
    return error


def judge_error(error: Exception) -> ScoringCallError:
    """Rate limits, timeouts, and server errors are retryable; bad requests and malformed output are not."""
    kind = classify_model_error(error)
    retryable = kind is ProviderErrorKind.RATE_LIMIT or (
        kind is ProviderErrorKind.UNAVAILABLE and not isinstance(error, UnexpectedModelBehavior)
    )
    return ScoringCallError("judge", kind, retryable=retryable)


class RagasJudge(InstructorBaseRagasLLM):
    """Structured output through a Pydantic AI model built by our provider plugins."""

    def __init__(self, model: Model, usage: UsageCounter) -> None:
        self._model = model
        self._usage = usage

    def generate(self, prompt: str, response_model: type[Any]) -> Any:
        return asyncio.run(self.agenerate(prompt, response_model))

    async def agenerate(self, prompt: str, response_model: type[Any]) -> Any:
        agent: Agent[None, BaseModel] = Agent(self._model, output_type=response_model, model_settings=JUDGE_SETTINGS)
        try:
            result = await agent.run(prompt)
        except (ModelAPIError, AgentRunError, OSError, OutboundRefusedError) as error:
            raise _record(judge_error(error)) from error
        self._usage.add(result.usage)
        return result.output


class RagasEmbedding(BaseRagasEmbedding):
    """Our workspace embedder; the async methods run the synchronous call in a worker thread."""

    def __init__(self, embedder: TextEmbedder) -> None:
        super().__init__(cache=None)
        self._embedder = embedder

    def embed_text(self, text: str, **_: Any) -> list[float]:
        try:
            return list(self._embedder.embed(text))
        except ScoringCallError as error:
            raise _record(error) from error

    async def aembed_text(self, text: str, **_: Any) -> list[float]:
        return await asyncio.to_thread(self.embed_text, text)


class _KnownVectors(BaseRagasEmbedding):
    """Vectors fetched beforehand, for a metric that reads them synchronously."""

    def __init__(self, vectors: Mapping[str, list[float]]) -> None:
        super().__init__(cache=None)
        self._vectors = vectors

    def embed_text(self, text: str, **_: Any) -> list[float]:
        return self._vectors[text]

    async def aembed_text(self, text: str, **_: Any) -> list[float]:
        return self._vectors[text]


class SimilarityMetric:
    """Ragas' semantic similarity with the texts embedded first.

    Ragas calls the synchronous `embed_text` inside its async `ascore`. Our embedder starts an event loop of its
    own, which Python refuses on a thread whose loop already runs, so every score would be lost.
    """

    def __init__(self, embedding: RagasEmbedding) -> None:
        self._embedding = embedding

    async def ascore(self, reference: str, response: str) -> Any:
        texts = [text or " " for text in (reference, response)]  # Ragas embeds a space for an empty text.
        vectors = await asyncio.gather(*(self._embedding.aembed_text(text) for text in texts))
        known = _KnownVectors(dict(zip(texts, vectors, strict=True)))
        return await ragas_metrics.SemanticSimilarity(embeddings=known).ascore(reference=reference, response=response)


@dataclass(frozen=True, slots=True)
class Models:
    judge: RagasJudge | None
    embedding: RagasEmbedding | None


def build_metrics(names: Sequence[MetricName], models: Models) -> Mapping[MetricName, Metric]:
    """Ragas collections metrics for canonical names. The service guarantees the models each one needs."""
    return {name: _metric(name, models) for name in names}


def _metric(name: MetricName, models: Models) -> Metric:  # noqa: PLR0911 - one branch per metric
    match name:
        case MetricName.FAITHFULNESS:
            return ragas_metrics.Faithfulness(llm=_judge(models))
        case MetricName.ANSWER_RELEVANCY:
            return ragas_metrics.AnswerRelevancy(llm=_judge(models), embeddings=_embedding(models))
        case MetricName.ANSWER_CORRECTNESS:
            return ragas_metrics.AnswerCorrectness(llm=_judge(models), embeddings=_embedding(models))
        case MetricName.SEMANTIC_SIMILARITY:
            return SimilarityMetric(_embedding(models))
        case MetricName.CONTEXT_PRECISION:
            return ragas_metrics.ContextPrecisionWithReference(llm=_judge(models))
        case MetricName.CONTEXT_RECALL:
            return ragas_metrics.ContextRecall(llm=_judge(models))
        case MetricName.CONTEXT_RELEVANCE:
            return ragas_metrics.ContextRelevance(llm=_judge(models), max_retries=CONTEXT_RELEVANCE_ATTEMPTS)


def _judge(models: Models) -> RagasJudge:
    if models.judge is None:
        raise ValueError("this metric needs a judge model")
    return models.judge


def _embedding(models: Models) -> RagasEmbedding:
    if models.embedding is None:
        raise ValueError("this metric needs an embedding model")
    return models.embedding
