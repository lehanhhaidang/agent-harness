"""What readers see of the citations a model writes, however it cuts or miscopies them."""

from uuid import UUID

import pytest

from services.chat import citations
from services.chat.citations import CitedAnswer, ref_of
from services.chat.contracts import MessageSource

SOURCE = MessageSource(
    position=1,
    knowledge_base_id=UUID(int=1),
    document_id=UUID(int=2),
    document_name="Leave.pdf",
    segment_id=UUID(int=3),
    page=None,
    score=0.9,
    content="Leave is 12 days.",
)


@pytest.fixture(autouse=True)
def _fixed_ref(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(citations, "source_ref", lambda *_: "34777f")


def shown(*pieces: str) -> str:
    answer = CitedAnswer("", [SOURCE], visible=True)
    text = "".join(answer.write(piece) for piece in pieces) + answer.flush()
    assert text == answer.text
    return text


def test_the_id_of_the_source_is_the_one_used_here() -> None:
    assert ref_of(SOURCE) == "34777f"


@pytest.mark.parametrize(
    "marker",
    ["[src:34777]", "[src:34777ff]", "[src:34777g]", "[src:xyz]", "[src:]", "[src: 34777, 34777ff]", "【src:34777】"],
)
def test_a_miscopied_id_is_removed_and_never_guessed(marker: str) -> None:
    text = f"12 days {marker}."
    assert shown(text) == "12 days."
    assert shown(*text) == "12 days."


@pytest.mark.parametrize("marker", ["[src:34777f]", "[src:34777f, 34777]", "[src:34777; src:34777f]"])
def test_the_right_id_is_cited_also_beside_a_wrong_one(marker: str) -> None:
    text = f"12 days {marker}."
    assert shown(text) == "12 days [1]."
    assert shown(*text) == "12 days [1]."


def test_an_id_cut_between_two_pieces_shows_nothing_of_it() -> None:
    assert shown("12 days [src:34", "777].") == "12 days."


@pytest.mark.parametrize("end", ["[src", "[src:", "[src:347", "[src:34777f", "[src:34777f, 3"])
def test_a_marker_the_model_never_finished_is_removed(end: str) -> None:
    assert shown(f"12 days {end}") == "12 days"
    assert shown(*f"12 days {end}") == "12 days"


@pytest.mark.parametrize(
    "text", ["[xem thêm]", "a[s", "a [", "a ", "[source: Leave.pdf]", "[src/app.ts]", "[src:img/a.png]", "src:34777"]
)
def test_other_text_stays_as_it_is(text: str) -> None:
    assert shown(text) == text
    assert shown(*text) == text
