"""CSV that opens safely in a spreadsheet."""

import csv
import io
from collections.abc import Iterable, Sequence

BYTE_ORDER_MARK = "\ufeff"
"""Tells Excel the file is UTF-8."""
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def csv_text(columns: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    writer.writerows([_inert(cell) for cell in row] for row in rows)
    return BYTE_ORDER_MARK + buffer.getvalue()


def _inert(cell: str) -> str:
    """A cell that starts like a formula would be run by the spreadsheet; a leading quote makes it text
    (OWASP, CSV injection). Arguments and names come from models and end users."""
    return f"'{cell}" if cell.startswith(FORMULA_STARTS) else cell
