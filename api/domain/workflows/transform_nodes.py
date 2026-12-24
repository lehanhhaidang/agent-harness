"""Settings and catalog metadata for data transforms. Paths always address the original item."""

from collections.abc import Callable, Iterable
from functools import partial
from typing import Annotated, Any, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, ValidationError, model_validator

from domain.workflows.collections import Binding, Path, StrictRecord
from domain.workflows.definition import Definition, Settings
from domain.workflows.structured import check_schema
from enums.workflows import Effect, Keep, NodeType

type RequiredPath = Annotated[Path, Field(min_length=1)]
type Name = Annotated[str, Field(min_length=1)]
COMPARE_PORTS = ("only_a", "same", "different", "only_b")


class Transform(StrictRecord):
    retry: int = 0
    on_error: str = "stop"


class Single(Transform):
    source: Binding


class Assignment(StrictRecord):
    action: str = Field(pattern="^(set|copy|rename|remove)$")
    path: Path = []
    target: str = ""
    value: Any = None

    @model_validator(mode="after")
    def validate_fields(self) -> Self:
        if self.action != "set" and not self.path:
            raise ValueError("missing_path")
        if self.action != "remove" and not self.target:
            raise ValueError("missing_target")
        return self


class Edit(Single):
    fields: list[Assignment] = Field(min_length=1)
    keep: bool = True

    @model_validator(mode="after")
    def validate_names(self) -> Self:
        names = [a.target for a in self.fields if a.action != "remove"]
        if len(set(names)) != len(names):
            raise ValueError("field_collision")
        return self


class Project(Single):
    path: RequiredPath
    target: Name
    keep: bool = True


class DateTime(Project):
    timezone: str = ""
    destination: Name = "UTC"
    seconds: int = 0
    format: str = ""

    @model_validator(mode="after")
    def validate_zones(self) -> Self:
        try:
            ZoneInfo(self.destination)
            if self.timezone:
                ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as error:
            raise ValueError("invalid_timezone") from error
        return self


class Aggregate(Single):
    path: Path = []
    target: Name = "rows"


class SortKey(StrictRecord):
    path: RequiredPath
    kind: str = Field(pattern="^(string|number|boolean)$")
    descending: bool = False
    nulls_first: bool = False


class Sort(Single):
    keys: list[SortKey] = Field(min_length=1)


class Limit(Single):
    limit: int = Field(ge=0)
    last: bool = False


class Dedupe(Single):
    keys: list[RequiredPath] = Field(min_length=1)
    last: bool = False
    persistent: bool = False
    mode: Annotated[Keep, Field(strict=False)] = Keep.SEEN
    """Used only with `persistent`."""

    @property
    def by_mark(self) -> bool:
        return self.persistent and self.mode is not Keep.SEEN

    @model_validator(mode="after")
    def validate_keys(self) -> Self:
        if self.by_mark and len(self.keys) != 1:
            raise ValueError("one_key")
        return self


class Metric(StrictRecord):
    operation: str = Field(pattern="^(count|sum|min|max|average)$")
    path: Path = []
    target: Name

    @model_validator(mode="after")
    def validate_operand(self) -> Self:
        if self.operation != "count" and not self.path:
            raise ValueError("missing_path")
        return self


class Summary(Single):
    groups: list[RequiredPath] = []
    metrics: list[Metric] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_names(self) -> Self:
        names = [m.target for m in self.metrics] + [str(p[-1]) for p in self.groups]
        if len(set(names)) != len(names):
            raise ValueError("field_collision")
        return self


class Pair(Transform):
    a_path: RequiredPath = ["items"]
    b_path: RequiredPath = ["items"]
    a_key: RequiredPath = ["id"]
    b_key: RequiredPath = ["id"]


class Merge(Pair):
    join: str = Field(default="append", pattern="^(append|inner|left|full)$")
    duplicates: str = Field(default="error", pattern="^(first|all|error)$")


class Compare(Pair):
    fields: list[RequiredPath] = []


class Code(Single):
    code: Name
    mode: str = Field(default="item", pattern="^(item|batch)$")
    output_schema: dict[str, Any]

    @model_validator(mode="after")
    def validate_output(self) -> Self:
        check_schema(self.output_schema)
        return self


class Html(Project):
    selector: Name
    attribute: str = ""
    many: bool = False


class Convert(Project):
    reverse: bool = False


def _check(model: type[Transform], settings: Settings) -> Iterable[str | tuple[str, str]]:
    try:
        model.model_validate(settings)
    except ValidationError as error:
        for issue in error.errors():
            key = str((issue["loc"] or ("settings",))[0])
            if "field_collision" in issue["msg"]:
                yield ("fields" if model is Edit else "metrics", "field_collision")
            elif "one_key" in issue["msg"]:
                yield ("keys", "one_key")
            elif model is Limit and key == "limit":
                yield ("limit", "invalid_limit")
            else:
                yield key


def _dedupe_effect(settings: Settings) -> Effect:
    return Effect.WRITE if settings.get("persistent") else Effect.NONE


def _node(kind: NodeType, model: type[Transform], *aliases: str, summary: tuple[str, ...]) -> Definition:
    effects: dict[type[Transform], Effect | Callable[[Settings], Effect]] = {
        Code: Effect.READ,
        Dedupe: _dedupe_effect,
    }
    fields = {"items", "received", "count"}
    ports = ("out",)
    collections = ("items",)
    if model is Merge:
        fields.update({"unmatched_a", "unmatched_b"})
    if model is Compare:
        ports = COMPARE_PORTS
        fields.update(ports)
        collections += ports
    if model is Dedupe:
        fields.add("discarded")
        collections += ("discarded",)
    return Definition(
        kind,
        "data",
        frozenset(fields),
        partial(_check, model),
        aliases=aliases,
        settings_model=model,
        effect=effects.get(model, Effect.NONE),
        can_fail=model is Code,
        summary=summary,
        mode="item" if issubclass(model, (Project, Edit)) else "collection",
        require_all_inputs=model is Compare,
        input_ports=("a", "b") if issubclass(model, Pair) else ("in",),
        ports=ports,
        collection_fields=collections,
    )


TRANSFORM_NODES = (
    _node(NodeType.EDIT_FIELDS, Edit, "Set", "Rename Keys", summary=("fields",)),
    _node(NodeType.DATE_TIME, DateTime, summary=("path", "format")),
    _node(NodeType.SPLIT_OUT, Project, "Flatten", summary=("path",)),
    _node(NodeType.AGGREGATE, Aggregate, summary=("path", "target")),
    _node(NodeType.SORT, Sort, summary=("keys",)),
    _node(NodeType.LIMIT, Limit, summary=("limit",)),
    _node(NodeType.REMOVE_DUPLICATES, Dedupe, "Unique", summary=("keys",)),
    _node(NodeType.SUMMARIZE, Summary, "Group by", summary=("metrics", "groups")),
    _node(NodeType.MERGE, Merge, "Join", "Append", summary=("join",)),
    _node(NodeType.COMPARE_DATASETS, Compare, "Diff", summary=("a_key", "b_key")),
    _node(NodeType.CODE, Code, "Python", summary=("mode",)),
    _node(NodeType.HTML, Html, "CSS selector", summary=("selector",)),
    _node(NodeType.MARKDOWN, Convert, summary=("path",)),
    _node(NodeType.XML, Convert, summary=("path",)),
)
