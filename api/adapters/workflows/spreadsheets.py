"""Spreadsheet conversion. Preserve strings as data, never workbook expressions."""

from collections.abc import Iterator
from io import BytesIO
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.utils.exceptions import InvalidFileException

from services.workflows.run_contracts import NodeFailedError


class Spreadsheets:
    def read(self, raw: bytes) -> Iterator[tuple[str, list[Any]]]:
        try:
            book = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
            try:
                for sheet in book.worksheets:
                    for row in sheet.iter_rows(values_only=True):
                        yield sheet.title, list(row)
            finally:
                book.close()
        except (InvalidFileException, KeyError, ValueError, IndexError) as error:
            raise NodeFailedError("invalid_workbook") from error

    def write(self, rows: list[list[Any]]) -> bytes:
        book = Workbook(write_only=True)
        sheet = book.create_sheet()
        for row in rows:
            cells = []
            for value in row:
                cell = WriteOnlyCell(sheet, value=value)
                if isinstance(value, str):
                    cell.data_type = "s"
                cells.append(cell)
            sheet.append(cells)
        out = BytesIO()
        book.save(out)
        return out.getvalue()
