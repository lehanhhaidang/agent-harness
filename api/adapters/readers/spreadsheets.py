"""CSV and XLSX rows to sections, one per row, as `column: value` pairs.

The first non-empty row is the header. A row becomes `Header A: value; Header B: value`,
skipping empty cells, so each row is searchable with its column names, the same row format
established platforms use. Each row is its own section, so chunks never mix rows.
"""

import csv
import io
import zipfile
from collections.abc import Iterable, Sequence

from openpyxl import load_workbook

from domain.ingestion.chunking import Section
from services.ingestion.contracts import ReadError, ReadFailure

_DELIMITERS = ",;\t|"


def read_csv(text: str) -> list[Section]:
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=_DELIMITERS)
        rows = list(csv.reader(io.StringIO(text), dialect))
    except csv.Error:
        rows = list(csv.reader(io.StringIO(text)))
    return _row_sections(rows)


def read_xlsx(data: bytes) -> list[Section]:
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except (ValueError, KeyError, OSError, zipfile.BadZipFile) as error:
        raise ReadError(ReadFailure.UNREADABLE) from error
    try:
        sections: list[Section] = []
        for sheet in workbook.worksheets:
            rows = ([_cell_text(v) for v in row] for row in sheet.iter_rows(values_only=True))
            sections.extend(_row_sections(rows))
        return sections
    finally:
        workbook.close()


def _row_sections(rows: Iterable[Sequence[str]]) -> list[Section]:
    header: list[str] | None = None
    sections: list[Section] = []
    for row in rows:
        cells = [c.strip() for c in row]
        if not any(cells):
            continue
        if header is None:
            header = cells
            continue
        pairs = [f"{_name(header, i)}: {value}" for i, value in enumerate(cells) if value]
        sections.append(Section(text="; ".join(pairs)))
    return sections


def _name(header: Sequence[str], index: int) -> str:
    if index < len(header) and header[index]:
        return header[index]
    return f"Column {index + 1}"


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)
