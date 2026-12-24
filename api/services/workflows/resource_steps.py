"""Run resource operations with trusted, workspace-scoped adapters."""

import csv
import json
import zlib
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlencode, urljoin, urlsplit
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from defusedxml.ElementTree import fromstring

from domain.workflows.collections import MISSING, CollectionContext, CollectionError, read_path
from domain.workflows.nodes import REGISTRY
from domain.workflows.resource_nodes import (
    RESOURCE_NODES,
    Compression,
    Convert,
    Extract,
    Feed,
    Format,
    Operation,
    Request,
    ResponseKind,
    Settings,
    Table,
    TextRequest,
)
from domain.workflows.rows import Output, Row, Rows, token
from domain.workflows.values import fill, fill_all, fill_typed
from enums.workflows import Effect, NodeType
from services.http_credentials.contracts import HttpAuth, HttpCredentialId, HttpCredentialNotFoundError
from services.ingestion.contracts import ReadError
from services.workflows.file_operations import compress, convert, extract, read_file
from services.workflows.resources import WebResponse, WorkflowResources
from services.workflows.run_contracts import HttpFailedError, NodeFailedError, NodeResult
from services.workflows.step_contracts import Step, StepTools
from services.workflows.transform_steps import source_rows


def _url(url: str, query: dict[str, str]) -> str:
    parts = urlsplit(url)
    return parts._replace(query="&".join(filter(None, [parts.query, urlencode(query)])), fragment="").geturl()


def _next(settings: Request, url: str, body: Any) -> str | None:
    if not settings.next_path:
        return None
    value = read_path(body, settings.next_path)
    if value is MISSING:
        raise NodeFailedError("pagination_path_missing")
    if value is None or value == "":
        return None
    if type(value) not in (int, str):
        raise NodeFailedError("invalid_cursor")
    if settings.cursor_param:
        return _url(settings.url, {**settings.query, settings.cursor_param: str(value)})
    return urljoin(url, str(value))


def _body(response: WebResponse, settings: Request, resources: WorkflowResources, step: Step) -> dict[str, Any]:
    if settings.response == ResponseKind.FILE:
        ref = resources.save(step.workspace_id, step.run_id, settings.filename, response.data)
        return {"file": ref.model_dump(mode="json")}
    if settings.response == ResponseKind.TEXT:
        return {"body": response.data.decode()}
    body = json.loads(response.data) if response.data else None
    if (
        settings.graphql
        and isinstance(body, dict)
        and body.get("errors")
        and not (settings.partial_data and body.get("data"))
    ):
        raise NodeFailedError("graphql_errors")
    return {"body": body}


def _auth(step: Step, resources: WorkflowResources, settings: Request) -> HttpAuth | None:
    if settings.credential_id is None:
        return None
    try:
        return resources.credentials.auth(step.workspace_id, HttpCredentialId(settings.credential_id))
    except HttpCredentialNotFoundError as error:
        raise NodeFailedError(
            "credential_missing", "The credential of this step was deleted. Choose another one.", retryable=False
        ) from error


def pages(step: Step, resources: WorkflowResources, settings: Request) -> Iterator[Row]:
    auth = _auth(step, resources, settings)
    url = _url(settings.url, settings.query)
    seen = set()
    while url:
        if url in seen:
            raise NodeFailedError("pagination_cycle")
        if len(seen) >= min(settings.pages, resources.limits.max_items):
            raise NodeFailedError("page_limit_exceeded")
        seen.add(url)
        response = resources.http.request(settings.method.value, url, settings.headers, settings.body, auth)
        value = _body(response, settings, resources, step)
        yield {"status": response.status, "headers": response.headers, **value}
        url = _next(settings, url, value.get("body"))


def _feed(step: Step, resources: WorkflowResources, feed: Feed, seen: set[str]) -> Iterator[Row]:
    raw = resources.http.request("GET", feed.url, {}, None, None)
    root = fromstring(raw.data, forbid_dtd=True)
    for item in root.iter():
        if item.tag.split("}")[-1] not in ("item", "entry"):
            continue
        fields = {e.tag.split("}")[-1]: e.get("href") or e.text or "" for e in item}
        guid = fields.get("guid") or fields.get("id") or fields.get("link")
        if feed.only_new:
            if not guid:
                raise NodeFailedError("feed_id_required")
            key = json.dumps([feed.url, guid])
            if key in seen or not resources.claim(step.workspace_id, step.run_id, step.node_key, key):
                continue
            seen.add(key)
        yield fields


def _fetch(step: Step, resources: WorkflowResources, rows: Rows, out: Output, config: Request | Feed) -> None:
    seen: set[str] = set()
    for row in rows if config.source else [{"json": {}, "sources": []}]:
        scope = {**step.scope, "item": row["json"]}
        given = config.model_dump(mode="json", exclude={"source"})
        values = fill_all(given, scope)
        if isinstance(config, Request) and not isinstance(config, TextRequest):
            values["body"] = fill_typed(given["body"], scope)
        results = (
            pages(step, resources, Request.model_validate(values))
            if isinstance(config, Request)
            else _feed(step, resources, Feed.model_validate(values), seen)
        )
        for index, result in enumerate(results):
            # Each page is a new source, including requests with no incoming collection.
            offset = len(out.rows)
            origin = {
                "run": out.context.run,
                "node_key": step.node_key,
                "port": "out",
                "path": ["items"],
                "index": offset,
                "item_id": token([out.context.run, step.key, offset]),
            }
            out.emit(result, [row, {"sources": [origin]}], index)


def _archive(step: Step, resources: WorkflowResources, config: Compression, rows: Rows) -> list[tuple[str, bytes]]:
    inputs = []
    total = 0
    for row in rows:
        entry = read_file(step, resources, row["json"])
        total += len(entry[1])
        if total > resources.ceiling():
            raise NodeFailedError("archive_limit_exceeded")
        inputs.append(entry)
    return compress(inputs, config, resources)


def _table(step: Step, resources: WorkflowResources, config: Table, rows: Rows, out: Output) -> None:
    if config.operation == Operation.SEARCH and config.limit > resources.limits.max_items:
        raise NodeFailedError("item_limit_exceeded")
    stored = resources.store.rows(step.workspace_id, config, [r["json"] for r in rows])
    for i, result in enumerate(stored):
        out.emit(result, [] if config.operation == Operation.SEARCH else [rows[i]])


def _converted(step: Step, resources: WorkflowResources, config: Convert, rows: Rows) -> tuple[str, bytes]:
    if config.format is Format.MARKDOWN:
        data = fill(config.text, step.scope).encode()
    else:
        data = convert([r["json"] for r in rows], config, resources)
    return fill(config.filename, step.scope), data


def _apply(step: Step, resources: WorkflowResources, config: Settings, rows: Rows, out: Output) -> None:
    if isinstance(config, Request | Feed):
        _fetch(step, resources, rows, out, config)
    elif isinstance(config, Extract):
        if config.file_id:
            rows = [{"json": {"file_id": str(config.file_id)}, "sources": []}]
        for row in rows:
            file = read_file(step, resources, row["json"])
            for index, data in enumerate(extract(file, config, resources)):
                out.emit(data, [row], index)
    elif isinstance(config, Table):
        _table(step, resources, config, rows, out)
    elif isinstance(config, Compression | Convert):
        if isinstance(config, Convert):
            files = [_converted(step, resources, config, rows)]
        else:
            files = _archive(step, resources, config, rows)
        for name, data in files:
            ref = resources.save(step.workspace_id, step.run_id, name, data)
            out.emit({"file": ref.model_dump(mode="json")}, rows)


def _once(error: NodeFailedError, sent: int) -> NodeFailedError:
    """The error of a step that changes something: no retry unless surely nothing was done yet."""
    if not isinstance(error, HttpFailedError):
        return NodeFailedError(error.code, error.message, retryable=False)
    if error.may_have_acted and error.status is None:
        return NodeFailedError(
            "tool_outcome_unknown",
            "The connection broke before the answer came, so the action may or may not have happened. It was not "
            "repeated.",
        )
    if error.may_have_acted or sent:
        return NodeFailedError(error.code, error.message, retryable=False)
    return error


def execute_resource(step: Step, deps: StepTools) -> NodeResult:
    context = CollectionContext(str(step.run_id), deps.limits.max_items, deps.limits.max_body_bytes)
    out = Output(context, step.node_key)
    try:
        return _execute(step, deps, context, out)
    except NodeFailedError as error:
        # A feed that marks entries as read finds its own marks again, so reading it twice is safe.
        writes = REGISTRY[step.kind, step.version].effect_of(step.settings) is Effect.WRITE
        if not writes or step.kind is NodeType.RSS_FEED_READ:
            raise
        raise _once(error, len(out.rows)) from error


def _execute(step: Step, deps: StepTools, context: CollectionContext, out: Output) -> NodeResult:
    if deps.resources is None:
        raise NodeFailedError("resources_unavailable")
    model = REGISTRY[step.kind, step.version].settings_model
    assert model
    try:
        config = model.model_validate(step.settings)
        assert isinstance(config, Request | Feed | Table | Convert | Extract | Compression)
        rows = source_rows(step, config.source, context) if config.source else []
        _apply(step, deps.resources, config, rows, out)
        result = {"items": out.rows, "count": len(out.rows)}
        context.check(result)
        return NodeResult(result, "out")
    except CollectionError as error:
        raise NodeFailedError(error.code, str(error)) from error
    except (
        ValueError,
        TypeError,
        OverflowError,
        RecursionError,
        csv.Error,
        ReadError,
        ParseError,
        BadZipFile,
        zlib.error,
        OSError,
        NotImplementedError,
    ) as error:
        raise NodeFailedError("invalid_resource") from error


RESOURCE_RUNNERS = {(spec.kind, spec.version): execute_resource for spec in RESOURCE_NODES}
