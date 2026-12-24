"""Google Sheets: https://developers.google.com/workspace/sheets/api/reference/rest (spec W11-05)."""

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from typing import Any

from services.workflows.integrations.base import Api, Call, Choice, Integration, Row, at
from services.workflows.run_contracts import NodeFailedError

DRIVE = "https://www.googleapis.com/drive/v3"
ROW_NUMBER = "row_number"
_LINK = re.compile(r"/d/([\w-]+)")
_AREA_START = re.compile(r"(?:.*!)?[A-Z]*(\d+)")


def _refuse(message: str) -> NodeFailedError:
    return NodeFailedError("invalid_value", message)


def _spreadsheet(text: str) -> str:
    """An id, or the one in a link."""
    found = _LINK.search(text)
    return found[1] if found else text.strip()


def _area(sheet: str, part: str = "") -> str:
    """A sheet or a part of it in A1 notation."""
    name = "'" + sheet.replace("'", "''") + "'"
    return f"{name}!{part}" if part else name


def _letters(number: int) -> str:
    """The 1st column is A, the 27th AA."""
    letters = ""
    while number:
        number, rest = divmod(number - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _column_number(letters: str) -> int:
    clean = letters.strip().upper()
    if not re.fullmatch(r"[A-Z]{1,3}", clean):
        raise _refuse(f"{letters[:20]} is not a column such as A or AB.")
    number = 0
    for letter in clean:
        number = number * 26 + ord(letter) - 64
    return number


class _Sheet:
    """One sheet of a spreadsheet."""

    def __init__(self, api: Api, spreadsheet: str, name: str) -> None:
        self.api, self.name, self.path = api, name, at("spreadsheets", _spreadsheet(spreadsheet))

    @classmethod
    def of(cls, call: Call) -> "_Sheet":
        return cls(call.api, call.values["spreadsheet_id"], call.values["sheet"])

    def _values(self, part: str, action: str = "") -> str:
        return f"{self.path}{at('values', _area(self.name, part))}{action}"

    def read(self, part: str = "", **query: Any) -> Row:
        return self.api.get(self._values(part), query)

    def header(self, row: int) -> list[str]:
        found = self.read(f"{row}:{row}").get("values") or [[]]
        return [str(name) for name in found[0]]

    def write(self, part: str, values: list[list[Any]], how: str) -> None:
        self.api.call("PUT", self._values(part), {"valueInputOption": how}, {"values": values})

    def append(self, header_row: int, values: list[list[Any]], how: str) -> None:
        query = {"valueInputOption": how, "insertDataOption": "INSERT_ROWS"}
        self.api.call("POST", self._values(f"A{header_row}", ":append"), query, {"values": values})

    def change(self, cells: list[Row], how: str) -> None:
        body: Row = {"valueInputOption": how, "data": cells}
        self.api.call("POST", f"{self.path}/values:batchUpdate", body=body)

    def clear(self, part: str) -> None:
        self.api.call("POST", self._values(part, ":clear"), body={})

    def request(self, request: Row) -> Row:
        return self.api.call("POST", f"{self.path}:batchUpdate", body={"requests": [request]}) or {}

    def about(self) -> Row:
        """What Google knows of the sheet: its id, and how many rows it has."""
        for properties in _sheets(self.api, self.path):
            if properties["title"] == self.name:
                return properties
        raise _refuse(f"There is no sheet {self.name}.")


def _sheets(api: Api, path: str) -> list[Row]:
    found = api.get(path, {"fields": "sheets.properties(title,sheetId,gridProperties.rowCount)"})["sheets"]
    return [sheet["properties"] for sheet in found]


# ---------- reading ----------


def _rows(call: Call) -> Iterable[Row]:
    values, sheet = call.values, _Sheet.of(call)
    query = {"valueRenderOption": values["show"], "dateTimeRenderOption": values["show_dates"]}
    found = sheet.read(_part(values.get("range", "")), **query)
    first = _first_row(found.get("range", "")) if values.get("range") else 1
    lines = found.get("values") or []
    header = values["header_row"] - 1
    names = _names(lines[header]) if len(lines) > header else []
    kept = _matching(call, _objects(lines, names, first, values))
    return list(kept)[:1] if values.get("first_only") else kept


def _part(text: str) -> str:
    """A range without the sheet people may have written before it."""
    return text.rpartition("!")[2].strip()


def _first_row(area: str) -> int:
    found = _AREA_START.match(area)
    return int(found[1]) if found else 1


def _names(cells: Sequence[Any]) -> list[str]:
    return [str(cell).strip() or f"column_{number}" for number, cell in enumerate(cells, 1)]


def _objects(lines: Sequence[Sequence[Any]], names: list[str], first: int, values: Mapping[str, Any]) -> Iterable[Row]:
    for index, line in enumerate(lines[values["data_row"] - 1 :], values["data_row"] - 1):
        if not any(cell != "" for cell in line):
            if values["read_until"] == "empty":
                return
            continue
        cells = [*line, *[""] * (len(names) - len(line))]
        yield {ROW_NUMBER: first + index, **dict(zip(names, cells, strict=False))}


def _matching(call: Call, rows: Iterable[Row]) -> Iterable[Row]:
    filters = call.values.get("filters") or []
    together = any if call.values["match"] == "any" else all
    for row in rows:
        fits = (_same(row.get(each["column"], ""), each.get("value", "")) for each in filters)
        if not filters or together(fits):
            yield row


def _same(cell: Any, wanted: Any) -> bool:
    return _plain(cell) == _plain(wanted)


def _plain(value: Any) -> str:
    """How a value reads in a cell: 5.0 and "5" are the same."""
    if isinstance(value, bool):
        return str(value).upper()
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


# ---------- writing ----------


def _given(call: Call) -> list[Row]:
    """The columns to write for each row."""
    if call.values["columns_from"] == "row":
        return [dict(row) for row in call.rows]
    return [{each["column"]: each.get("value", "") for each in values.get("columns") or []} for values in call.every]


def _columns(call: Call, sheet: _Sheet, names: list[str], rows: list[Row]) -> list[str]:
    """The sheet's columns, with the ones it lacks added when asked."""
    new = [name for name in dict.fromkeys(key for row in rows for key in row) if name not in {*names, ROW_NUMBER}]
    if not new or (names and call.values["extra"] == "ignore"):
        return names
    if names and call.values["extra"] == "error":
        raise _refuse(f"The sheet has no column {new[0]}.")
    everything = [*names, *new]
    sheet.write(f"A{call.values['header_row']}", [everything], call.values["cell_format"])
    return everything


def _cell(value: Any) -> Any:
    if value is None:
        return ""
    return json.dumps(value, ensure_ascii=False) if isinstance(value, dict | list) else value


def _lines(names: list[str], rows: list[Row]) -> list[list[Any]]:
    return [[_cell(row.get(name)) for name in names] for row in rows]


def _append(call: Call) -> Iterable[Row]:
    rows, sheet, header_row = _given(call), _Sheet.of(call), call.values["header_row"]
    names = _columns(call, sheet, sheet.header(header_row), rows)
    sheet.append(header_row, _lines(names, rows), call.values["cell_format"])
    return rows


def _found(call: Call, sheet: _Sheet) -> tuple[list[str], dict[str, int]]:
    """The columns, and the row each value of the match column is on. The first of equal values counts."""
    values = call.values
    lines = sheet.read(valueRenderOption="UNFORMATTED_VALUE").get("values") or []
    header, match = values["header_row"] - 1, values["match_column"]
    names = [str(name) for name in lines[header]] if len(lines) > header else []
    if match == ROW_NUMBER:
        return names, {str(number): number for number in range(1, len(lines) + 1)}
    if match not in names:
        raise _refuse(f"The sheet has no column {match}.")
    column, places = names.index(match), {}
    for number, line in enumerate(lines[values["data_row"] - 1 :], values["data_row"]):
        if len(line) > column and line[column] != "":
            places.setdefault(_plain(line[column]), number)
    return names, places


def _change(call: Call, *, add: bool) -> Iterable[Row]:
    rows, sheet, match = _given(call), _Sheet.of(call), call.values["match_column"]
    if any(_plain(row.get(match, "")) in {"", "None"} for row in rows):
        raise _refuse(f"A row has no value for {match}, which finds the row to change.")
    names, places = _found(call, sheet)
    names = _columns(call, sheet, names, rows)
    changed, new, cells = [], [], []
    for row in rows:
        place = places.get(_plain(row[match]))
        if place is None:
            new.append(row)
            continue
        changed.append(row)
        for name, value in row.items():
            if name in names and name != match:
                part = f"{_letters(names.index(name) + 1)}{place}"
                cells.append({"range": _area(sheet.name, part), "values": [[_cell(value)]]})
    if cells:
        sheet.change(cells, call.values["cell_format"])
    if add and new:
        sheet.append(call.values["header_row"], _lines(names, new), call.values["cell_format"])
    return rows if add else changed


def _update(call: Call) -> Iterable[Row]:
    return _change(call, add=False)


def _upsert(call: Call) -> Iterable[Row]:
    return _change(call, add=True)


def _clear(call: Call) -> Iterable[Row]:
    values, what, sheet = call.values, call.values["what"], _Sheet.of(call)
    if what == "rows":
        part = f"{values['start_row']}:{values['start_row'] + values['count'] - 1}"
    elif what == "columns":
        start = _column_number(values["start_column"])
        part = f"{_letters(start)}:{_letters(start + values['count'] - 1)}"
    elif what == "range":
        part = _part(values["range"])
    elif values.get("keep_header"):
        rows = sheet.about()["gridProperties"]["rowCount"]
        if rows < 2:
            return []
        part = f"2:{rows}"
    else:
        part = ""
    sheet.clear(part)
    return [{"cleared": _area(values["sheet"], part)}]


def _remove(call: Call) -> Iterable[Row]:
    values, sheet = call.values, _Sheet.of(call)
    columns = values["what"] == "columns"
    start = (_column_number(values["start_column"]) if columns else values["start_row"]) - 1
    span = {
        "sheetId": sheet.about()["sheetId"],
        "dimension": "COLUMNS" if columns else "ROWS",
        "startIndex": start,
        "endIndex": start + values["count"],
    }
    sheet.request({"deleteDimension": {"range": span}})
    return [{"removed": values["count"], "what": values["what"]}]


# ---------- sheets and spreadsheets ----------


def _color(text: str) -> Row:
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", text.strip()):
        raise _refuse(f"{text[:20]} is not a color such as #ff8800.")
    parts = [int(text.strip()[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return dict(zip(("red", "green", "blue"), parts, strict=True))


def _sheet_create(call: Call) -> Iterable[Row]:
    values = call.values
    properties: Row = {"title": values["title"]}
    if color := values.get("tab_color"):
        properties["tabColorStyle"] = {"rgbColor": _color(color)}
    if values.get("hidden"):
        properties["hidden"] = True
    if "index" in values:
        properties["index"] = values["index"]
    made = _Sheet(call.api, values["spreadsheet_id"], "").request({"addSheet": {"properties": properties}})
    return [made["replies"][0]["addSheet"]["properties"]]


def _sheet_delete(call: Call) -> Iterable[Row]:
    sheet = _Sheet.of(call)
    sheet.request({"deleteSheet": {"sheetId": sheet.about()["sheetId"]}})
    return [{"deleted": sheet.name}]


def _spreadsheet_create(call: Call) -> Iterable[Row]:
    values = call.values
    body: Row = {"properties": {"title": values["title"]}}
    if locale := values.get("locale"):
        body["properties"]["locale"] = locale
    if names := values.get("sheets"):
        body["sheets"] = [{"properties": {"title": str(name)}} for name in names]
    return [call.api.call("POST", "/spreadsheets", body=body)]


def _spreadsheet_delete(call: Call) -> Iterable[Row]:
    spreadsheet = _spreadsheet(call.values["spreadsheet_id"])
    replace(call.api, base=DRIVE).call("DELETE", at("files", spreadsheet))
    return [{"deleted": spreadsheet}]


# ---------- lookups ----------


def _find_spreadsheets(api: Api, text: str, _: Sequence[str]) -> Iterable[Choice]:
    named = text.replace("\\", "\\\\").replace("'", "\\'")
    query = "mimeType = 'application/vnd.google-apps.spreadsheet' and trashed = false"
    if named:
        query += f" and name contains '{named}'"
    asked = {"q": query, "orderBy": "modifiedTime desc", "pageSize": 100, "fields": "files(id,name)"}
    return [(file["id"], file["name"]) for file in replace(api, base=DRIVE).get("/files", asked)["files"]]


def _find_sheets(api: Api, text: str, by: Sequence[str]) -> Iterable[Choice]:
    if not by or not by[0]:
        return []
    titles = [sheet["title"] for sheet in _sheets(api, at("spreadsheets", _spreadsheet(by[0])))]
    return [(title, title) for title in titles if text.lower() in title.lower()]


def _find_columns(api: Api, text: str, by: Sequence[str]) -> Iterable[Choice]:
    if len(by) < 2 or not all(by[:2]):
        return []
    names = _Sheet(api, by[0], by[1]).header(1)
    return [(name, name) for name in names if name and text.lower() in name.lower()]


GOOGLE_SHEETS = Integration(
    "https://sheets.googleapis.com/v4",
    {
        "rows": _rows,
        "append": _append,
        "upsert": _upsert,
        "update": _update,
        "clear": _clear,
        "remove": _remove,
        "sheet_create": _sheet_create,
        "sheet_delete": _sheet_delete,
        "spreadsheet_create": _spreadsheet_create,
        "spreadsheet_delete": _spreadsheet_delete,
    },
    {"spreadsheets": _find_spreadsheets, "sheets": _find_sheets, "columns": _find_columns},
    at_once=frozenset({"append", "upsert", "update"}),
)
