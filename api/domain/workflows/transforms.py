"""Pure row and collection operations. Read all assignment operands before any mutation."""

from collections.abc import Callable
from copy import deepcopy
from operator import itemgetter
from typing import Any

from domain.workflows.collections import CollectionError, Path, matches_type, read_path
from domain.workflows.marks import Mark, read_mark
from domain.workflows.markup import date_time, extract, markdown, xml
from domain.workflows.rows import Output, Row, Rows, check_count, token, value
from domain.workflows.transform_nodes import Convert, DateTime, Dedupe, Edit, Html, Metric, Project, Sort, Summary
from enums.workflows import NodeType


def _remove(data: Row, path: Path) -> None:
    parent = read_path(data, path[:-1])
    key = path[-1]
    if isinstance(parent, dict):
        parent.pop(key, None)
    elif isinstance(parent, list) and isinstance(key, int) and 0 <= key < len(parent):
        del parent[key]


def edit(config: Edit, rows: Rows, out: Output) -> None:
    for i, row in enumerate(rows):
        data = deepcopy(row["json"]) if config.keep else {}
        changes = {}
        for field in config.fields:
            operand = field.value if field.action == "set" else value(row, field.path, i)
            if field.action in {"remove", "rename"}:
                _remove(data, field.path)
            if field.action != "remove":
                if field.action == "rename" and field.target in row["json"] and field.path != [field.target]:
                    raise CollectionError("field_collision", f"Item {i + 1}: {field.target}")
                changes[field.target] = operand
        out.emit({**data, **changes}, [row])


def _convert(kind: NodeType, config: Project, raw: Any) -> Any:
    if isinstance(config, Convert) and kind is NodeType.XML and config.reverse:
        return xml(raw, reverse=True)
    if not isinstance(raw, str):
        raise CollectionError("item_type_mismatch", "Expected a string.")
    if isinstance(config, Html):
        return extract(config, raw)
    if isinstance(config, DateTime):
        return date_time(config, raw)
    if isinstance(config, Convert) and kind is NodeType.MARKDOWN:
        return markdown(raw, reverse=config.reverse)
    return xml(raw, reverse=False)


def _split_parent(row: Row, path: Path, index: int) -> Row:
    """A correlated batch stores a source slice per child, outside the model's JSON."""
    link = row.get("correlation")
    if not isinstance(link, dict) or link.get("path") != path:
        return row
    spans = link.get("spans")
    span = spans[index] if isinstance(spans, list) and index < len(spans) else None
    if not (
        isinstance(span, list)
        and len(span) == 2
        and all(type(v) is int for v in span)
        and 0 <= span[0] <= span[1] <= len(row["sources"])
    ):
        raise CollectionError("correlation_mismatch", "Invalid source span.")
    return {"sources": row["sources"][span[0] : span[1]]}


def project(kind: NodeType, config: Project, rows: Rows, out: Output) -> None:
    for i, row in enumerate(rows):
        raw = value(row, config.path, i)
        data = row["json"] if config.keep else {}
        try:
            if kind is NodeType.SPLIT_OUT:
                if not isinstance(raw, list):
                    raise CollectionError("collection_expected", "Expected an array.")
                check_count(out.context, len(out.rows) + len(raw))
                for index, child in enumerate(raw):
                    out.emit({**data, config.target: child}, [_split_parent(row, config.path, index)], index)
            else:
                out.emit({**data, config.target: _convert(kind, config, raw)}, [row])
        except CollectionError as error:
            raise CollectionError(error.code, f"Item {i + 1}: {config.path}. {error}") from error


def sort(config: Sort, rows: Rows) -> Rows:
    ordered = list(enumerate(rows))
    for key in reversed(config.keys):
        missing = []
        present = []
        for i, row in ordered:
            operand = value(row, key.path, i)
            if operand is None:
                missing.append((i, row))
            elif matches_type(operand, key.kind):
                present.append((operand, i, row))
            else:
                raise CollectionError("item_type_mismatch", f"Item {i + 1}: {key.path} expected {key.kind}")
        sorted_rows = [(i, row) for _, i, row in sorted(present, key=itemgetter(0), reverse=key.descending)]
        ordered = missing + sorted_rows if key.nulls_first else sorted_rows + missing
    return [row for _, row in ordered]


def _key(paths: list[Path], row: Row, index: int) -> str:
    return token([token(value(row, path, index)) for path in paths])


def dedupe(config: Dedupe, rows: Rows, out: Output, claim: Callable[[str], bool]) -> Rows:
    keys = [_key(config.keys, row, i) for i, row in enumerate(rows)]
    selected = {}
    for i, key in enumerate(keys):
        if config.last or key not in selected:
            selected[key] = i
    discarded = []
    for i, (row, key) in enumerate(zip(rows, keys, strict=True)):
        if selected[key] == i and (not config.persistent or claim(key)):
            out.append(row)
        else:
            discarded.append(row)
    return discarded


def keep_newer(config: Dedupe, rows: Rows, out: Output, newer: Callable[[list[Mark]], list[bool]]) -> Rows:
    """Every value is read before `newer` stores anything, so one bad item leaves the mark as it was."""
    marks = []
    for i, row in enumerate(rows):
        try:
            marks.append(read_mark(config.mode, value(row, config.keys[0], i)))
        except CollectionError as error:
            raise CollectionError(error.code, f"Item {i + 1}: {error}") from error
    discarded = []
    for row, passes in zip(rows, newer(marks), strict=True):
        if passes:
            out.append(row)
        else:
            discarded.append(row)
    return discarded


def _metric(metric: Metric, group: list[tuple[int, Row]]) -> Any:
    if metric.operation == "count":
        return len(group)
    numbers = []
    for i, row in group:
        number = value(row, metric.path, i)
        if number is None:
            continue
        if not matches_type(number, "number"):
            raise CollectionError("item_type_mismatch", f"Item {i + 1}: {metric.path} expected number")
        numbers.append(number)
    if not numbers:
        return None
    if metric.operation == "average":
        return sum(numbers) / len(numbers)
    return {"min": min, "max": max, "sum": sum}[metric.operation](numbers)


def summarize(config: Summary, rows: Rows, out: Output) -> None:
    groups: dict[str, list[tuple[int, Row]]] = {} if config.groups else {token([]): []}
    for i, row in enumerate(rows):
        groups.setdefault(_key(config.groups, row, i), []).append((i, row))
    for group in groups.values():
        data = {str(path[-1]): value(group[0][1], path, group[0][0]) for path in config.groups}
        data.update({metric.target: _metric(metric, group) for metric in config.metrics})
        out.emit(data, [row for _, row in group])
