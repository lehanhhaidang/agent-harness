import pytest

from domain.prompts.citations import replace_markers, split_unfinished


@pytest.mark.parametrize(
    ("text", "ids"),
    [
        ("a [src:3f9a2c].", [["3f9a2c"]]),
        ("a [src:3f9a2c][src:000001]", [["3f9a2c"], ["000001"]]),
        ("a [src:3f9a2c, src:000001]", [["3f9a2c", "000001"]]),
        ("a [SRC: 3F9A2C; 000001]", [["3f9a2c", "000001"]]),
        ("a 【src:3f9a2c】", [["3f9a2c"]]),
        ("a [src:xyz] [src:3f9a2] [src:3f9a2c1]", [[], [], []]),
        ("a[1] = [src] src:3f9a2c [src/app.ts]", []),
    ],
)
def test_markers_are_read_in_the_forms_models_write(text: str, ids: list[list[str]]) -> None:
    found: list[list[str]] = []

    def write(refs: list[str], _: int) -> str:
        found.append(refs)
        return "[1]"

    replace_markers(text, write)

    assert found == ids


def test_a_removed_marker_takes_its_space_along() -> None:
    assert replace_markers("12 days [src:3f9a2c], paid.", lambda *_: "") == "12 days, paid."


@pytest.mark.parametrize("cut", range(1, 22))
def test_a_marker_cut_anywhere_is_held_back(cut: int) -> None:
    text = "12 days [src:3f9a2c]."

    ready, held = split_unfinished(text[:cut])
    again, rest = split_unfinished(held + text[cut:])

    assert "[" not in ready or "]" in ready
    assert replace_markers(ready, lambda *_: "") + replace_markers(again, lambda *_: "") == "12 days."
    assert rest == ""


def test_ordinary_brackets_are_not_held_back() -> None:
    assert split_unfinished("see [link") == ("see [link", "")
    assert split_unfinished("x [src:" + "a" * 300) == ("x [src:" + "a" * 300, "")
