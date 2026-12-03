"""Scoring of retrieval candidates on one scale (pure functions).

Sources: the weighted hybrid score, the TF-IDF formula, and computing IDF over the candidate set
follow the weighted rerank of an established platform: `score = vector_weight × vector cosine +
keyword_weight × TF-IDF cosine`, with `idf = ln((1 + N) / (1 + df)) + 1` over the N candidates.
Raw full-text ranks and vector distances are not comparable, so keywords are rescored here.
"""

import math
from collections import Counter
from collections.abc import Sequence


def keyword_scores(query_tokens: Sequence[str], candidate_tokens: Sequence[Sequence[str]]) -> list[float]:
    """TF-IDF cosine between the query and each candidate, IDF computed over the candidates.

    Returns one score in [0, 1] per candidate, in order; 0 when the query has no tokens.
    """
    total = len(candidate_tokens)
    candidate_counts = [Counter(tokens) for tokens in candidate_tokens]
    document_frequency: Counter[str] = Counter()
    for counts in candidate_counts:
        document_frequency.update(counts.keys())

    def idf(token: str) -> float:
        return math.log((1 + total) / (1 + document_frequency[token])) + 1

    query = {token: count * idf(token) for token, count in Counter(query_tokens).items()}
    return [
        _cosine(query, {token: count * idf(token) for token, count in counts.items()}) for counts in candidate_counts
    ]


def weighted_score(vector_score: float, keyword_score: float, vector_weight: float) -> float:
    """`vector_weight × vector_score + (1 − vector_weight) × keyword_score`."""
    return vector_weight * vector_score + (1.0 - vector_weight) * keyword_score


def _cosine(left: dict[str, float], right: dict[str, float]) -> float:
    numerator = sum(weight * right[token] for token, weight in left.items() if token in right)
    denominator = math.sqrt(sum(w * w for w in left.values())) * math.sqrt(sum(w * w for w in right.values()))
    return numerator / denominator if denominator else 0.0
