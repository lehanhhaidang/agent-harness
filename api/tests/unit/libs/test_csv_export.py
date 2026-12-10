import csv
import io

from libs.csv_export import csv_text


def test_cells_keep_their_text_and_never_become_formulas() -> None:
    text = csv_text(["a", "b"], [['=HYPERLINK("x")', 'Xin chào, "An"\n'], ["-1+1", "fine"]])

    assert text.startswith("\ufeff")
    assert list(csv.reader(io.StringIO(text[1:]))) == [
        ["a", "b"],
        ['\'=HYPERLINK("x")', 'Xin chào, "An"\n'],
        ["'-1+1", "fine"],
    ]
