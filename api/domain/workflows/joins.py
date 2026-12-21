"""Ordered two-input joins. An emitted empty port participates, skipped ports are handled by scheduling."""

from typing import Any

from domain.workflows.collections import MISSING, CollectionError, Path, read_path
from domain.workflows.rows import Output, Row, Rows, check_count, token, value
from domain.workflows.transform_nodes import COMPARE_PORTS, Compare, Merge


def _index(rows: Rows, path: Path, port: str, *, unique: bool, nullable: bool) -> dict[str, list[int]]:
    groups: dict[str, list[int]] = {}
    for i, row in enumerate(rows):
        key = value(row, path, i)
        if key is None and nullable:
            continue
        if key is None or isinstance(key, (dict, list)):
            raise CollectionError("invalid_key", f"{port} item {i + 1}: {path} expected a non-null scalar.")
        indices = groups.setdefault(token(key), [])
        if indices and unique:
            raise CollectionError("duplicate_key", f"{port} items {indices[0] + 1}, {i + 1}: {path}")
        indices.append(i)
    return groups


def merge(config: Merge, left: Rows, right: Rows, out: Output) -> dict[str, Any]:
    if config.join == "append":
        check_count(out.context, len(left) + len(right))
        for row in left + right:
            out.append(row)
        return {"unmatched_a": 0, "unmatched_b": 0}
    return _match(config, left, right, out)


def _match(config: Merge, left: Rows, right: Rows, out: Output) -> dict[str, Any]:
    unique = config.duplicates == "error"
    _index(left, config.a_key, "a", unique=unique, nullable=True)
    groups = _index(right, config.b_key, "b", unique=unique, nullable=True)
    pairs = []
    matched = set()
    size = missing = 0
    for i, row in enumerate(left):
        matches = groups.get(token(value(row, config.a_key, i)), [])
        if config.duplicates == "first":
            matches = matches[:1]
        missing += int(not matches)
        size += len(matches) or int(config.join != "inner")
        check_count(out.context, size)
        pairs.append((row, matches))
        matched.update(matches)
    extra = len(right) - len(matched)
    check_count(out.context, size + (extra if config.join == "full" else 0))
    for row, matches in pairs:
        if not matches and config.join != "inner":
            out.emit({"a": row["json"], "b": None}, [row])
        for j in matches:
            out.emit({"a": row["json"], "b": right[j]["json"]}, [row, right[j]])
    if config.join == "full":
        for j, row in enumerate(right):
            if j not in matched:
                out.emit({"a": None, "b": row["json"]}, [row])
    return {"unmatched_a": missing, "unmatched_b": extra}


def _diff(left: Row, right: Row, paths: list[Path]) -> list[Path]:
    changes = []
    for path in paths or [[key] for key in sorted(left.keys() | right.keys())]:
        a, b = read_path(left, path), read_path(right, path)
        if a is not b and (a is MISSING or b is MISSING or token(a) != token(b)):
            changes.append(path)
    return changes


def compare(config: Compare, left: Rows, right: Rows, out: Output) -> dict[str, Rows]:
    a = _index(left, config.a_key, "a", unique=True, nullable=False)
    b = _index(right, config.b_key, "b", unique=True, nullable=False)
    check_count(out.context, len(a.keys() | b.keys()))
    ports: dict[str, Rows] = {key: [] for key in COMPARE_PORTS}
    for key, (i,) in a.items():
        row = left[i]
        if key not in b:
            out.append(row)
            ports["only_a"].append(row)
            continue
        other = right[b[key][0]]
        changes = _diff(row["json"], other["json"], config.fields)
        if changes:
            data = {"a": row["json"], "b": other["json"], "changes": changes}
            ports["different"].append(out.emit(data, [row, other]))
        else:
            ports["same"].append(out.emit(row["json"], [row, other]))
    for key, (i,) in b.items():
        if key not in a:
            out.append(right[i])
            ports["only_b"].append(right[i])
    return ports
