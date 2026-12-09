"""An HTTP tool's form as a one-operation OpenAPI document (spec P3-04, item 8). Pure functions.

The form becomes an OpenAPI 3.0 document, so it runs through the same reader, store, and caller as
an import. Body parameters become a JSON object of the declared fields only: the model fills named
fields and never writes a raw body.
"""

import json
import re
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from services.tools.custom_contracts import HttpToolForm, HttpToolInvalidError

METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE"})
TYPES = frozenset({"string", "number", "integer", "boolean"})
LOCATIONS = frozenset({"path", "query", "header", "body"})
PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,63}$")
OPERATION_ID = "call"


def http_tool_document(form: HttpToolForm) -> tuple[str, str, dict[str, str]]:
    """The OpenAPI document (JSON), the server URL, and the fixed query values.

    Raises `HttpToolInvalidError` naming every problem.
    """
    problems = _form_problems(form)
    parts = urlsplit(form.url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        problems.append("The URL must be a full http or https URL.")
    fixed_query, query_placeholders = _query(parts.query, problems)
    path = parts.path or "/"
    _match_placeholders(form, set(PLACEHOLDER.findall(path)), query_placeholders, problems)
    if problems:
        raise HttpToolInvalidError(" ".join(problems))
    server = f"{parts.scheme}://{parts.netloc}"
    document = {
        "openapi": "3.0.3",
        "info": {"title": form.name, "version": "1"},
        "servers": [{"url": server}],
        "paths": {path: {form.method.lower(): _operation(form)}},
    }
    return json.dumps(document), server, fixed_query


def _form_problems(form: HttpToolForm) -> list[str]:
    problems: list[str] = []
    if not form.name.strip():
        problems.append("The name is required.")
    if not form.description.strip():
        problems.append("The description is required: the model reads it to decide when to call the tool.")
    if form.method.upper() != form.method or form.method not in METHODS:
        problems.append(f"The method must be one of {', '.join(sorted(METHODS))}.")
    seen: set[str] = set()
    for parameter in form.parameters:
        if not NAME.match(parameter.name):
            problems.append(f"{parameter.name!r} is not a valid parameter name.")
        if parameter.name in seen:
            problems.append(f"The parameter {parameter.name} is declared twice.")
        seen.add(parameter.name)
        if parameter.type not in TYPES:
            problems.append(f"The parameter {parameter.name} has an unknown type {parameter.type}.")
        if parameter.location not in LOCATIONS:
            problems.append(f"The parameter {parameter.name} has an unknown location {parameter.location}.")
    return problems


def _query(query: str, problems: list[str]) -> tuple[dict[str, str], set[str]]:
    fixed: dict[str, str] = {}
    placeholders: set[str] = set()
    for key, value in parse_qsl(query, keep_blank_values=True):
        match = PLACEHOLDER.fullmatch(value)
        if match is None:
            fixed[key] = value
        elif match.group(1) != key:
            problems.append(f"The query placeholder {value} must use its own name: {key}={{{key}}}.")
        else:
            placeholders.add(key)
    return fixed, placeholders


def _match_placeholders(
    form: HttpToolForm, path_placeholders: set[str], query_placeholders: set[str], problems: list[str]
) -> None:
    declared = {where: {p.name for p in form.parameters if p.location == where} for where in ("path", "query")}
    for where, used in (("path", path_placeholders), ("query", query_placeholders)):
        for name in sorted(used - declared[where]):
            problems.append(f"The {where} placeholder {{{name}}} has no {where} parameter.")
        for name in sorted(declared[where] - used):
            problems.append(f"The {where} parameter {name} has no {{{name}}} placeholder in the URL.")


def _operation(form: HttpToolForm) -> dict[str, Any]:
    operation: dict[str, Any] = {
        "operationId": OPERATION_ID,
        "description": form.description,
        "responses": {"200": {"description": "The response."}},
    }
    parameters = [
        {
            "name": p.name,
            "in": p.location,
            "required": p.required or p.location == "path",
            "description": p.description,
            "schema": {"type": p.type},
        }
        for p in form.parameters
        if p.location != "body"
    ]
    if parameters:
        operation["parameters"] = parameters
    body = [p for p in form.parameters if p.location == "body"]
    if body:
        schema: dict[str, Any] = {
            "type": "object",
            "properties": {p.name: {"type": p.type, "description": p.description} for p in body},
            "additionalProperties": False,
        }
        needed = [p.name for p in body if p.required]
        if needed:
            schema["required"] = needed
        operation["requestBody"] = {"required": bool(needed), "content": {"application/json": {"schema": schema}}}
    return operation
