import math

import pytest

from domain.retrieval.scoring import keyword_scores, rrf_score, weighted_score


def test_keyword_scores_are_tf_idf_cosines_over_the_candidates() -> None:
    candidates = [["nghỉ", "phép", "năm"], ["lương", "năm"], ["nghỉ", "phép", "nghỉ"]]

    scores = keyword_scores(["nghỉ", "phép"], candidates)

    idf_shared = math.log(4 / 3) + 1  # "nghỉ" and "phép" are in 2 of 3 candidates
    idf_nam = math.log(4 / 3) + 1
    query = [idf_shared, idf_shared]
    first = [idf_shared, idf_shared, idf_nam]
    expected_first = sum(q * d for q, d in zip(query, first[:2], strict=True)) / (
        math.hypot(*query) * math.hypot(*first)
    )
    assert scores[0] == pytest.approx(expected_first)
    assert scores[1] == 0.0
    assert 0.0 < scores[2] <= 1.0
    assert scores[2] > scores[0]


def test_identical_text_scores_one_and_no_tokens_score_zero() -> None:
    assert keyword_scores(["年假", "假期"], [["年假", "假期"]]) == [pytest.approx(1.0)]
    assert keyword_scores([], [["a"]]) == [0.0]
    assert keyword_scores(["a"], [[]]) == [0.0]
    assert keyword_scores(["a"], []) == []


def test_weighted_score_mixes_both_scales() -> None:
    assert weighted_score(1.0, 0.0, 0.7) == pytest.approx(0.7)
    assert weighted_score(0.5, 1.0, 0.7) == pytest.approx(0.65)
    assert weighted_score(0.2, 0.9, 1.0) == pytest.approx(0.2)
    assert weighted_score(0.2, 0.9, 0.0) == pytest.approx(0.9)


def test_rrf_score_normalizes_and_rewards_agreement() -> None:
    assert rrf_score(1, 1, 0.5) == pytest.approx(1.0)
    assert rrf_score(1, None, 0.5) == pytest.approx(0.5)
    assert rrf_score(None, 1, 0.5) == pytest.approx(0.5)
    assert rrf_score(2, 1, 0.5) > rrf_score(1, 20, 0.5)
