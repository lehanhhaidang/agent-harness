"""Bounded file extraction and conversion using untrusted names strictly as metadata."""

import csv
import json
from collections.abc import Iterable, Iterator
from io import BytesIO, StringIO
from typing import Any
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZipFile

from domain.workflows.resource_nodes import Compression, Convert, Extract, Format
from services.workflows.resources import WorkflowResources, check_name
from services.workflows.run_contracts import NodeFailedError
from services.workflows.step_contracts import Step


def _cell(value: Any) -> Any:
    return json.dumps(value, ensure_ascii=False) if isinstance(value, dict | list) else value


def _escape(value: Any) -> Any:
    if isinstance(value, str) and (
        value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\r", "\t", "\n"))
    ):
        return "'" + value
    return value


def convert(rows: list[dict[str, Any]], settings: Convert, resources: WorkflowResources) -> bytes:
    keys = settings.columns or list(dict.fromkeys(key for row in rows for key in row))
    if settings.format == Format.JSON:
        data = [{key: row.get(key) for key in keys} for row in rows] if settings.columns else rows
        return json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
    grid: list[list[Any]] = [list(keys), *([_cell(row.get(k)) for k in keys] for row in rows)]
    if settings.format == Format.XLSX:
        return resources.sheets.write(grid)
    out = StringIO(newline="")
    csv.writer(out).writerows([_escape(v) for v in row] for row in grid)
    return out.getvalue().encode()


def _rows(source: Iterable[tuple[str, list[Any]]], empty: bool) -> Iterator[dict[str, Any]]:
    current = None
    names: list[str] = []
    index = 0
    for sheet, row in source:
        if sheet != current:
            current = sheet
            index = 1
            names = [str(k) for k in row]
            if not names or len(names) != len(set(names)) or any(k in ("", "_sheet", "_row") for k in names):
                raise NodeFailedError("invalid_header")
            continue
        index += 1
        if len(row) != len(names):
            raise NodeFailedError("invalid_row")
        data = json.loads(json.dumps(dict(zip(names, row, strict=True)), default=str, allow_nan=False))
        yield {**{k: None if empty and v == "" else v for k, v in data.items()}, "_sheet": sheet, "_row": index}


def _archive(data: bytes, resources: WorkflowResources, *, sheet: bool = False) -> list[tuple[str, bytes]]:
    with ZipFile(BytesIO(data)) as archive:
        entries = [f for f in archive.infolist() if not f.is_dir()]
        if (not sheet and len(entries) > resources.limits.max_items) or sum(
            f.file_size for f in entries
        ) > resources.ceiling():
            raise NodeFailedError("archive_limit_exceeded")
        if len({f.filename.casefold() for f in entries}) != len(entries):
            raise NodeFailedError("archive_conflict")
        if sheet:
            return []
        for entry in entries:
            check_name(entry.filename)
            if entry.flag_bits & 1:
                raise NodeFailedError("encrypted_archive")
        return [(f.filename, archive.read(f)) for f in entries]


def extract(file: tuple[str, bytes], settings: Extract, resources: WorkflowResources) -> Iterator[dict[str, Any]]:
    name, data = file
    extension = name.rsplit(".", 1)[-1].lower()
    if extension == "csv":
        reader = csv.reader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        yield from _rows((("", row) for row in reader), settings.empty_as_null)
    elif extension == "xlsx":
        _archive(data, resources, sheet=True)
        yield from _rows(resources.sheets.read(data), settings.empty_as_null)
    elif extension == "json":
        value = json.loads(data)
        for item in value if settings.split and isinstance(value, list) else [value]:
            yield item if isinstance(item, dict) else {"value": item}
    elif extension in ("pdf", "txt", "md"):
        document = resources.reader.read(extension, data)
        yield {"text": "\n".join(part.text for part in document.sections)}
    else:
        raise NodeFailedError("unsupported_format")


def read_file(step: Step, resources: WorkflowResources, row: dict[str, Any]) -> tuple[str, bytes]:
    file = row.get("file", row)
    if not isinstance(file, dict) or not file.get("file_id"):
        raise NodeFailedError("file_required")
    ref, data = resources.read(step.workspace_id, UUID(str(file["file_id"])))
    return ref.name, data


def compress(
    files: list[tuple[str, bytes]], settings: Compression, resources: WorkflowResources
) -> list[tuple[str, bytes]]:
    if settings.decompress:
        if len(files) != 1:
            raise NodeFailedError("one_archive_required")
        return _archive(files[0][1], resources)
    if len({name.casefold() for name, _ in files}) != len(files):
        raise NodeFailedError("archive_conflict")
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for name, data in files:
            archive.writestr(name, data)
    return [(settings.filename, buffer.getvalue())]
