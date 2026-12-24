"""What the operations of every service share: calls to its API, paging, and dates."""

import json
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlencode

from services.http_credentials.contracts import HttpAuth
from services.workflows.resources import Body, ResourceHttp
from services.workflows.run_contracts import NodeFailedError

type Row = dict[str, Any]
type Choice = tuple[str, str]
"""A value and what people read."""


@dataclass(frozen=True, slots=True)
class Api:
    """One service's API with the step's credential."""

    http: ResourceHttp
    base: str
    auth: HttpAuth | None = None
    headers: Mapping[str, str] = field(default_factory=dict)

    def raw(self, method: str, path: str, query: Mapping[str, Any] | None = None, body: Body = None) -> bytes:
        """`path` is joined as it is: put values in it with `at`.
        A tuple in `query` repeats its name. Raises `NodeFailedError`."""
        given = [(name, value) for name, value in (query or {}).items() if value is not None]
        sent = [
            (name, _text(each)) for name, value in given for each in (value if isinstance(value, tuple) else [value])
        ]
        url = f"{self.base}{path}{f'?{urlencode(sent)}' if sent else ''}"
        return self.http.request(method, url, dict(self.headers), body, self.auth).data

    def call(self, method: str, path: str, query: Mapping[str, Any] | None = None, body: Body = None) -> Any:
        data = self.raw(method, path, query, body)
        try:
            return json.loads(data) if data else None
        except ValueError as error:
            raise NodeFailedError("invalid_resource", "The service did not answer with JSON.") from error

    def download(self, url: str) -> bytes:
        """A public address the service gave, asked without the credential."""
        return self.http.request("GET", url, {}, None, None).data

    def get(self, path: str, query: Mapping[str, Any] | None = None) -> Any:
        return self.call("GET", path, query)


def _text(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return ",".join(map(_text, value)) if isinstance(value, list) else str(value)


def at(*parts: Any) -> str:
    """A path from values, none of which can leave its place."""
    return "".join(f"/{quote(str(part), safe='')}" for part in parts)


@dataclass(frozen=True, slots=True)
class Call:
    """One run of an operation."""

    api: Api
    values: Mapping[str, Any]
    save: Callable[[str, bytes], Row]
    """Keeps a file; returns its reference."""
    open: Callable[[Row], tuple[str, bytes]]
    """The name and content of a file that a `files` field names."""
    every: Sequence[Mapping[str, Any]] = ()
    """The values for each row, for an integration that takes them all at once."""
    rows: Sequence[Row] = ()

    def given(self, *names: str) -> dict[str, Any]:
        return {name: self.values[name] for name in names if name in self.values}

    def first(self, rows: Iterable[Row]) -> Iterator[Row]:
        """As many rows as the step asks for."""
        limit = None if self.values.get("all") else int(self.values.get("limit", 100))
        for number, row in enumerate(rows):
            if limit is not None and number >= limit:
                return
            yield row

    @property
    def page_size(self) -> int | None:
        """What is worth asking for at once; None for as much as the service gives."""
        return None if self.values.get("all") else int(self.values.get("limit", 100))


type Run = Callable[[Call], Iterable[Row]]
type Ask = Callable[[Call, str], Row]
"""Sends a question that is answered at an address; returns what the service said."""
type Lookup = Callable[[Api, str, Sequence[str]], Iterable[Choice]]
"""From the text typed so far, and the settings the list depends on."""


@dataclass(frozen=True, slots=True)
class Integration:
    base: str
    operations: Mapping[str, Run]
    lookups: Mapping[str, Lookup] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)
    at_once: frozenset[str] = frozenset()
    """Operations that run once for all rows of the source, not once per row."""
    asks: Mapping[str, Ask] = field(default_factory=dict)


def iso(milliseconds: float) -> str:
    return datetime.fromtimestamp(milliseconds / 1000, UTC).isoformat().replace("+00:00", "Z")


def moment(name: str, text: str) -> datetime:
    """A date or a date with a time, in ISO 8601."""
    try:
        return datetime.fromisoformat(text.strip())
    except ValueError as error:
        raise NodeFailedError("invalid_value", f"The value of {name} is not a date such as 2026-12-31.") from error
