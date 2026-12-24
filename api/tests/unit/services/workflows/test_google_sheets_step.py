"""Google Sheets' operations (spec W11-05)."""

from typing import Any
from urllib.parse import unquote

import pytest

from enums.workflows import NodeType
from services.workflows.run_contracts import NodeFailedError
from services.workflows.service_steps import lookup_options
from tests.unit.services.workflows.test_service_steps import SOURCE, Web, run

DOC = "https://docs.google.com/spreadsheets/d/1AbC_d-9/edit#gid=0"
AT = {"spreadsheet_id": DOC, "sheet": "Sales' 26"}
SHEETS = {"sheets": [{"properties": {"title": "Sales' 26", "sheetId": 77}}]}
HEADER = "/values/%27Sales%27%27%2026%27%211%3A1"
ALL = "/values/%27Sales%27%27%2026%27"
VALUES = [["id", "name", "price"], ["1", "Gold", 5], [], ["2", "Oil", 7]]


def sheets(answers: dict[str, Any], rows: list[dict[str, Any]] | None = None, **settings: Any) -> tuple[Web, list[Any]]:
    web = Web(answers)
    scope = {"f": {"items": rows}} if rows is not None else None
    source = {"source": SOURCE} if rows is not None else {}
    return web, run(NodeType.GOOGLE_SHEETS, web, scope, **AT, **source, **settings)


def test_rows_become_objects_with_their_number() -> None:
    web, rows = sheets({ALL: {"values": VALUES}}, operation="rows")
    assert rows == [
        {"row_number": 2, "id": "1", "name": "Gold", "price": 5},
        {"row_number": 4, "id": "2", "name": "Oil", "price": 7},
    ]
    assert unquote(web.sent[0][1]) == "/v4/spreadsheets/1AbC_d-9/values/'Sales'' 26'"
    assert web.sent[0][2] == {"valueRenderOption": "UNFORMATTED_VALUE", "dateTimeRenderOption": "FORMATTED_STRING"}

    _, rows = sheets({ALL: {"values": VALUES}}, operation="rows", read_until="empty")
    assert [row["name"] for row in rows] == ["Gold"]
    filters = [{"column": "name", "value": "Oil"}, {"column": "price", "value": "5"}]
    _, rows = sheets({ALL: {"values": VALUES}}, operation="rows", filters=filters)
    assert rows == []
    _, rows = sheets({ALL: {"values": VALUES}}, operation="rows", filters=filters, match="any", first_only=True)
    assert [row["id"] for row in rows] == ["1"]


def test_a_part_of_a_sheet() -> None:
    web, rows = sheets({"D9": {"range": "'S'!B3:D9", "values": VALUES}}, operation="rows", range="B3:D9")
    assert unquote(web.sent[0][1]).endswith("/values/'Sales'' 26'!B3:D9")
    assert [row["row_number"] for row in rows] == [4, 6]


def test_added_rows_follow_the_columns_and_new_ones_are_made() -> None:
    rows = [{"name": "Tin", "id": 3, "tags": ["a"]}, {"id": 4, "name": None}]
    answers = {HEADER: {"values": [["id", "name"]]}, "%21A1": {}, ":append": {}}
    web, out = sheets(answers, rows, operation="append", columns_from="row")
    header, append = web.sent[1], web.sent[2]
    assert (header[0], header[3]) == ("PUT", {"values": [["id", "name", "tags"]]})
    assert (append[0], append[2]) == ("POST", {"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"})
    assert append[3] == {"values": [[3, "Tin", '["a"]'], [4, "", ""]]}
    assert out == rows

    web, _ = sheets(answers, rows, operation="append", columns_from="row", extra="ignore")
    assert web.sent[-1][3] == {"values": [[3, "Tin"], [4, ""]]}
    with pytest.raises(NodeFailedError, match="invalid_value"):
        sheets(answers, rows, operation="append", columns_from="row", extra="error")


def test_columns_filled_in_one_by_one() -> None:
    answers = {HEADER: {"values": [["id", "name"]]}, ":append": {}}
    columns = [{"column": "name", "value": "{{item.n}}!"}]
    web, out = sheets(answers, [{"n": "a"}, {"n": "b"}], operation="append", columns=columns, cell_format="RAW")
    assert web.sent[-1][3] == {"values": [["", "a!"], ["", "b!"]]}
    assert (web.sent[-1][2]["valueInputOption"], out) == ("RAW", [{"name": "a!"}, {"name": "b!"}])


def test_an_empty_sheet_gets_its_header() -> None:
    web, _ = sheets({HEADER: {}, "%21A1": {}, ":append": {}}, [{"a": 1}], operation="append", columns_from="row")
    assert web.sent[1][3] == {"values": [["a"]]}


def test_changing_rows_found_by_a_column() -> None:
    rows = [{"id": 2, "price": 9}, {"id": 5, "name": "New"}]
    answers = {ALL: {"values": VALUES}, ":batchUpdate": {}, ":append": {}}
    web, out = sheets(answers, rows, operation="upsert", columns_from="row", match_column="id")
    [_, change, append] = web.sent
    cell = {"range": "'Sales'' 26'!C4", "values": [[9]]}
    assert change[3] == {"valueInputOption": "USER_ENTERED", "data": [cell]}
    assert (append[3], out) == ({"values": [[5, "New", ""]]}, rows)

    web, out = sheets(answers, rows, operation="update", columns_from="row", match_column="id")
    assert ([sent[0] for sent in web.sent], out) == (["GET", "POST"], [rows[0]])

    by_number = [{"row_number": 2, "name": "Silver"}]
    web, _ = sheets(answers, by_number, operation="update", columns_from="row", match_column="row_number")
    assert web.sent[1][3]["data"] == [{"range": "'Sales'' 26'!B2", "values": [["Silver"]]}]
    with pytest.raises(NodeFailedError, match="invalid_value"):
        sheets(answers, [{"name": "x"}], operation="update", columns_from="row", match_column="id")


@pytest.mark.parametrize(
    ("settings", "area"),
    [
        ({"what": "sheet"}, ""),
        ({"what": "rows", "start_row": 3, "count": 2}, "!3:4"),
        ({"what": "columns", "start_column": "Z", "count": 2}, "!Z:AA"),
        ({"what": "range", "range": "Other!B2:C3"}, "!B2:C3"),
    ],
)
def test_clearing(settings: dict[str, Any], area: str) -> None:
    web, _ = sheets({":clear": {}}, operation="clear", **settings)
    assert unquote(web.sent[0][1]) == f"/v4/spreadsheets/1AbC_d-9/values/'Sales'' 26'{area}:clear"


def test_clearing_all_but_the_header() -> None:
    size = {"gridProperties": {"rowCount": 900}}
    found = {"sheets": [{"properties": {"title": "Sales' 26", "sheetId": 77, **size}}]}
    web, _ = sheets({"/1AbC_d-9": found, ":clear": {}}, operation="clear", what="sheet", keep_header=True)
    assert unquote(web.sent[1][1]).endswith("'Sales'' 26'!2:900:clear")


def test_removing_rows_and_sheets() -> None:
    answers = {"/1AbC_d-9": SHEETS, ":batchUpdate": {"replies": [{"addSheet": {"properties": {"sheetId": 9}}}]}}
    web, _ = sheets(answers, operation="remove", what="columns", start_column="B", count=2)
    span = {"sheetId": 77, "dimension": "COLUMNS", "startIndex": 1, "endIndex": 3}
    assert web.sent[-1][3] == {"requests": [{"deleteDimension": {"range": span}}]}
    web, _ = sheets(answers, operation="sheet_delete")
    assert web.sent[-1][3] == {"requests": [{"deleteSheet": {"sheetId": 77}}]}

    web = Web(answers)
    made = run(
        NodeType.GOOGLE_SHEETS, web, operation="sheet_create", spreadsheet_id=DOC, title="New", tab_color="#ff0000"
    )
    color = {"red": 1.0, "green": 0.0, "blue": 0.0}
    asked = {"title": "New", "tabColorStyle": {"rgbColor": color}}
    assert (web.sent[0][3], made) == ({"requests": [{"addSheet": {"properties": asked}}]}, [{"sheetId": 9}])


def test_whole_spreadsheets() -> None:
    web = Web({"/spreadsheets": {"spreadsheetId": "n", "spreadsheetUrl": "u"}})
    made = run(NodeType.GOOGLE_SHEETS, web, operation="spreadsheet_create", title="Report", sheets="A, B")
    assert web.sent[0][3] == {
        "properties": {"title": "Report"},
        "sheets": [{"properties": {"title": "A"}}, {"properties": {"title": "B"}}],
    }
    assert made == [{"spreadsheetId": "n", "spreadsheetUrl": "u"}]
    web = Web({"/files/1AbC_d-9": b""})
    run(NodeType.GOOGLE_SHEETS, web, operation="spreadsheet_delete", spreadsheet_id=DOC)
    assert web.sent[0][:2] == ("DELETE", "/drive/v3/files/1AbC_d-9")


def test_lookups() -> None:
    web: Any = Web(
        {"/files": {"files": [{"id": "1", "name": "It's"}]}, "/1AbC_d-9": SHEETS, HEADER: {"values": [["id"]]}}
    )
    kind = NodeType.GOOGLE_SHEETS
    assert lookup_options(kind, "spreadsheets", web, None, "it's") == [("1", "It's")]
    assert "name contains 'it\\'s'" in web.sent[0][2]["q"]
    assert lookup_options(kind, "sheets", web, None, "", [DOC]) == [("Sales' 26", "Sales' 26")]
    assert lookup_options(kind, "columns", web, None, "", [DOC, "Sales' 26"]) == [("id", "id")]
    assert lookup_options(kind, "columns", web, None, "", [DOC, ""]) == []
