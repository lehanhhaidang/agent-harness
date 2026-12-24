"""How tries are spread over passages and kinds (spec P7-05a)."""

from collections import Counter
from uuid import UUID

import pytest

from enums.evaluation import QuestionKind
from services.evaluation.question_generation import plan
from services.knowledge.contracts import SegmentId

KINDS = tuple(QuestionKind)


def _passages(count: int) -> list[SegmentId]:
    return [SegmentId(UUID(int=number)) for number in range(count)]


def test_kinds_are_split_evenly_and_every_try_has_its_own_passage() -> None:
    planned = plan(_passages(30), KINDS, 30)

    assert sorted(Counter(item.kind for item in planned[:20]).values()) == [5, 5, 5, 5]
    assert len({item.segment_id for item in planned}) == 30


@pytest.mark.parametrize(("passages", "kinds"), [(1, 4), (2, 4), (3, 4), (4, 4), (6, 4), (6, 3), (5, 1)])
def test_few_passages_are_used_again_but_never_for_the_same_kind(passages: int, kinds: int) -> None:
    planned = plan(_passages(passages), KINDS[:kinds], 1000)

    assert len(planned) == len(set(planned)) == passages * kinds
    assert len({item.segment_id for item in planned[:passages]}) == passages
