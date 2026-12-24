"""Reads a stream of server-sent events: https://html.spec.whatwg.org/multipage/server-sent-events.html

`httpx-sse` keeps a line of any length in memory; this reader refuses an event above a limit, as the server is one an
admin typed in.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass

_LINE = re.compile(rb"\r\n|\n|\r")
BOM = b"\xef\xbb\xbf"


class EventTooLargeError(Exception):
    """An event is larger than the reader takes."""


@dataclass(frozen=True, slots=True)
class ServerEvent:
    data: str
    name: str = "message"


class EventReader:
    """Feed it bytes as they come. `last_id` and `retry_seconds` hold what the server said last."""

    def __init__(self, max_bytes: int, last_id: str = "") -> None:
        self.last_id = last_id
        self.retry_seconds: float | None = None
        self._max_bytes = max_bytes
        self._rest = b""
        self._first = True
        self._data: list[str] = []
        self._name = ""
        self._size = 0

    def feed(self, chunk: bytes) -> Iterator[ServerEvent]:
        """Raises `EventTooLargeError`."""
        self._rest += chunk
        if self._first and len(self._rest) >= len(BOM):
            self._rest, self._first = self._rest.removeprefix(BOM), False
        start = 0
        for end in _LINE.finditer(self._rest):
            if end[0] == b"\r" and end.end() == len(self._rest):
                break  # its "\n" may be in the next chunk
            line, start = self._rest[start : end.start()], end.end()
            if event := self._line(line):
                yield event
        self._rest = self._rest[start:]
        self._check(len(self._rest))

    def _check(self, more: int) -> None:
        if self._size + more > self._max_bytes:
            raise EventTooLargeError

    def _line(self, line: bytes) -> ServerEvent | None:
        if not line:
            return self._end()
        name, _, raw = line.partition(b":")
        value = raw.removeprefix(b" ").decode("utf-8", "replace")
        if name == b"data":
            self._check(len(line))
            self._size += len(line)
            self._data.append(value)
        elif name == b"event":
            self._name = value
        elif name == b"id" and "\0" not in value:
            self.last_id = value
        elif name == b"retry" and value.isascii() and value.isdigit():
            self.retry_seconds = int(value) / 1000
        return None

    def _end(self) -> ServerEvent | None:
        data, name = self._data, self._name
        self._data, self._name, self._size = [], "", 0
        return ServerEvent("\n".join(data), name or "message") if data else None
