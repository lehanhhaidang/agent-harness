"""The highest number or latest time a workflow has handled, for keeping only newer items."""

import re
from datetime import UTC, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from typing import Any

from domain.workflows.collections import CollectionError
from enums.workflows import Keep

type Mark = Decimal | datetime
NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]{1,3})?")
MAX_LENGTH = 64


def read_mark(mode: Keep, value: Any) -> Mark:
    """A number is kept exact, since ids of some services do not fit a float. A time without a zone is UTC."""
    text = str(value) if isinstance(value, str | int | float) and not isinstance(value, bool) else ""
    found = _time(text) if mode is Keep.LATER else _number(text)
    if found is None or len(mark_text(found)) > MAX_LENGTH:
        kind = "a date and time" if mode is Keep.LATER else "a number"
        raise CollectionError("mark_value_invalid", f"Expected {kind}.")
    return found


def mark_text(mark: Mark) -> str:
    return mark.isoformat() if isinstance(mark, datetime) else str(mark)


def _number(text: str) -> Decimal | None:
    return Decimal(text) if NUMBER.fullmatch(text) else None


def _time(text: str) -> datetime | None:
    # Feeds write dates as email does: Thu, 24 Dec 2026 03:00:01 GMT.
    for parse in (datetime.fromisoformat, parsedate_to_datetime):
        try:
            time = parse(text)
            return (time if time.tzinfo else time.replace(tzinfo=UTC)).astimezone(UTC)
        except (ValueError, OverflowError):
            continue
    return None
