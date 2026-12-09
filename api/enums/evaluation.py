"""Enums of the evaluation slice. Metric names are canonical: no scoring library's own names leak out."""

from enum import StrEnum


class MetricName(StrEnum):
    FAITHFULNESS = "faithfulness"
    ANSWER_RELEVANCY = "answer_relevancy"
    ANSWER_CORRECTNESS = "answer_correctness"
    SEMANTIC_SIMILARITY = "semantic_similarity"
    CONTEXT_PRECISION = "context_precision"
    CONTEXT_RECALL = "context_recall"
    CONTEXT_RELEVANCE = "context_relevance"


class MetricGroup(StrEnum):
    ANSWER = "answer"
    RETRIEVAL = "retrieval"


class ScoreProblem(StrEnum):
    """Why one metric of one row has no value. The row's other metrics are unaffected."""

    MISSING_CONTEXTS = "missing_contexts"
    MISSING_EXPECTED_ANSWER = "missing_expected_answer"
    JUDGE_FAILED = "judge_failed"
    EMBEDDING_FAILED = "embedding_failed"
    NO_SCORE = "no_score"
    """The library returned no finite score, for example when no statements were found."""
