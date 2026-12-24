"""Settings shared by publish checks, the catalog and resource execution."""

import re
from collections.abc import Callable, Iterable, Mapping
from enum import StrEnum
from functools import partial
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, ValidationInfo, field_validator, model_validator

from domain.workflows.collections import Binding
from domain.workflows.definition import Definition
from domain.workflows.definition import Settings as RawSettings
from enums.workflows import Effect, NodeType


class Method(StrEnum):
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"


class Format(StrEnum):
    CSV = "csv"
    XLSX = "xlsx"
    JSON = "json"
    MARKDOWN = "md"


class ResponseKind(StrEnum):
    JSON = "json"
    TEXT = "text"
    FILE = "file"


class Operation(StrEnum):
    INSERT = "insert"
    UPDATE = "update"
    DELETE = "delete"
    UPSERT = "upsert"
    SEARCH = "search"


class ColumnKind(StrEnum):
    STRING = "string"
    NUMBER = "number"
    BOOLEAN = "boolean"


class TableSchema(BaseModel, frozen=True):
    name: str = Field(min_length=1, max_length=100)
    columns: dict[str, ColumnKind] = Field(min_length=1)
    key: str

    @model_validator(mode="after")
    def check(self) -> "TableSchema":
        if self.key not in self.columns or not all(k.strip() for k in self.columns):
            raise ValueError("invalid_key")
        if set(self.columns) & {"_revision", "_status", "_row_id"}:
            raise ValueError("reserved_column")
        return self


_HEADER_NAME = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]+")
_CONNECTION_HEADERS = frozenset(
    {"host", "content-length", "transfer-encoding", "connection", "keep-alive", "upgrade", "te", "trailer", "expect"}
)
_SECRET_HEADERS = ("authorization", "cookie", "token", "secret", "password", "apikey")


def _may_name(header: str) -> bool:
    """Whether a step may set this header itself. One that carries a secret belongs in a saved credential, since
    everyone who can read the workflow reads its settings."""
    letters = re.sub(r"[^a-z0-9]", "", header.lower())
    return (
        _HEADER_NAME.fullmatch(header) is not None
        and header.lower() not in _CONNECTION_HEADERS
        and not f"{header.lower()}-".startswith("x-auth-")
        and not any(word in letters for word in _SECRET_HEADERS)
    )


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    retry: int = 0
    on_error: str = "stop"


class Feed(Settings):
    source: Binding | None = None
    url: str = Field(min_length=1)
    only_new: bool = False


class Request(Settings):
    source: Binding | None = None
    url: str = Field(min_length=1)
    credential_id: UUID | None = None
    """A saved HTTP credential. Only the id is in the graph; the secret joins the request as it leaves."""
    method: Method = Method.GET
    read_only: bool = False
    """The builder vouches that this request changes nothing, such as a search by POST or a GraphQL query. It then
    runs again after a crash and in tests without asking."""
    query: dict[str, str] = Field(default_factory=dict)
    headers: dict[str, str] = Field(default_factory=dict)
    body: dict[str, Any] | list[Any] | None = None
    """A value that is exactly one variable keeps its type."""
    graphql: bool = False
    partial_data: bool = False
    response: ResponseKind = ResponseKind.JSON
    filename: str = "download.json"
    next_path: list[str | int] = Field(default_factory=list)
    cursor_param: str = ""
    pages: int = Field(default=1, ge=1)

    @field_validator("headers")
    @classmethod
    def check_headers(cls, value: dict[str, str]) -> dict[str, str]:
        if not all(_may_name(header) for header in value):
            raise ValueError("invalid_header")
        return value

    @model_validator(mode="after")
    def check(self) -> "Request":
        if self.graphql and (self.method != Method.POST or not isinstance(self.body, dict) or "query" not in self.body):
            raise ValueError("invalid_graphql")
        if (self.next_path or self.graphql) and self.response != ResponseKind.JSON:
            raise ValueError("json_required")
        if self.next_path and self.method != Method.GET:
            raise ValueError("pagination_requires_get")
        return self


class TextRequest(Request):
    """Version 1: every variable in the body becomes text, and the body is an object."""

    @field_validator("body")
    @classmethod
    def check_body(cls, value: Any) -> Any:
        if isinstance(value, list):
            raise ValueError("object_required")
        return value


class Extract(Settings):
    source: Binding | None = None
    file_id: UUID | None = None
    split: bool = False
    empty_as_null: bool = False

    @model_validator(mode="after")
    def check(self) -> "Extract":
        if bool(self.source) == bool(self.file_id):
            raise ValueError("one_file_source_required")
        return self


class Convert(Settings):
    """A file from rows (`source`), or from `text` when the format is Markdown."""

    format: Format = Format.CSV
    """First, because the checks below read it."""
    source: Binding | None = Field(default=None, validate_default=True)
    text: str = Field(default="", validate_default=True)
    columns: list[str] = Field(default_factory=list)
    filename: str = Field(default="export.csv", min_length=1)

    @field_validator("source")
    @classmethod
    def check_source(cls, value: Binding | None, info: ValidationInfo) -> Binding | None:
        if value is None and info.data.get("format") != Format.MARKDOWN:
            raise ValueError("source_required")
        return value

    @field_validator("text")
    @classmethod
    def check_text(cls, value: str, info: ValidationInfo) -> str:
        if info.data.get("format") == Format.MARKDOWN and not value.strip():
            raise ValueError("text_required")
        return value


class Compression(Settings):
    source: Binding
    decompress: bool = False
    filename: str = "archive.zip"


class Table(Settings):
    source: Binding | None = None
    table_id: UUID
    schema_version: int = Field(default=1, ge=1)
    operation: Operation
    where: dict[str, Any] = Field(default_factory=dict)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=10, ge=1)

    @model_validator(mode="after")
    def check(self) -> "Table":
        if self.source is None and self.operation != Operation.SEARCH:
            raise ValueError("source_required")
        return self


def _check(model: type[Settings], raw: Mapping[str, Any]) -> Iterable[str]:
    try:
        model.model_validate(raw)
    except ValidationError as error:
        for problem in error.errors():
            yield str((problem["loc"] or ("settings",))[0])


def _request_effect(settings: RawSettings) -> Effect:
    safe = settings.get("method", Method.GET) == Method.GET or settings.get("read_only") is True
    return Effect.READ if safe else Effect.WRITE


def _feed_effect(settings: RawSettings) -> Effect:
    return Effect.WRITE if settings.get("only_new") else Effect.READ


def _table_effect(settings: RawSettings) -> Effect:
    return Effect.READ if settings.get("operation") == Operation.SEARCH else Effect.WRITE


def _definition(
    kind: NodeType,
    model: type[Settings],
    *aliases: str,
    summary: tuple[str, ...],
    effect: Effect | Callable[[RawSettings], Effect] = Effect.READ,
    version: int = 1,
) -> Definition:
    return Definition(
        kind,
        "resources",
        frozenset({"items", "count"}),
        partial(_check, model),
        aliases=aliases,
        settings_model=model,
        collection_fields=("items",),
        effect=effect,
        can_fail=True,
        summary=summary,
        version=version,
    )


RESOURCE_NODES = (
    _definition(
        NodeType.HTTP_REQUEST, TextRequest, "GraphQL", "REST", summary=("method", "url"), effect=_request_effect
    ),
    _definition(
        NodeType.HTTP_REQUEST,
        Request,
        "GraphQL",
        "REST",
        summary=("method", "url"),
        effect=_request_effect,
        version=2,
    ),
    _definition(NodeType.RSS_FEED_READ, Feed, "Atom", summary=("url",), effect=_feed_effect),
    _definition(NodeType.EXTRACT_FROM_FILE, Extract, "Spreadsheet File", "CSV", "XLSX", "JSON", summary=("source",)),
    _definition(
        NodeType.CONVERT_TO_FILE,
        Convert,
        "Spreadsheet File",
        "CSV",
        "XLSX",
        "JSON",
        "Markdown",
        summary=("format", "filename"),
    ),
    _definition(NodeType.COMPRESSION, Compression, "ZIP", summary=("filename",)),
    _definition(NodeType.DATA_TABLE, Table, "Upsert", summary=("operation",), effect=_table_effect),
)
