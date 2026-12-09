"""`OpenApiReader` on openapi-spec-validator (spec P3-04, items 1-3).

Accepts OpenAPI 3.0, 3.1, and Swagger 2.0, as JSON or YAML (`yaml.safe_load`). Swagger 2.0 is read
directly (`definitions`, `parameters`, `consumes`), with no separate conversion step.

Invariant: reading never fetches anything. External `$ref`s (to files or URLs) are refused before
the validator runs, because the validator would otherwise try to retrieve them. Local `$ref`s are
resolved here at any depth; a reference cycle stops at `MAX_REF_DEPTH` and becomes an open object.
"""

import hashlib
import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

import yaml
from openapi_spec_validator import OpenAPIV2SpecValidator, OpenAPIV30SpecValidator, OpenAPIV31SpecValidator

from enums.tools import BodyKind, ParameterLocation
from services.tools.contracts import ToolHints
from services.tools.custom_contracts import OpenApiInvalidError, Operation, ParsedApi

MAX_REF_DEPTH = 10
METHODS = ("get", "put", "post", "delete", "patch", "head", "options")
READ_ONLY_METHODS = frozenset({"GET", "HEAD"})
JSON_TYPE = re.compile(r"^application/([a-z0-9.+-]*\+)?json\b|^\*/\*$")
FORM_TYPE = "application/x-www-form-urlencoded"
CONSEQUENTIAL = "x-openai-isConsequential"
OPEN_OBJECT: dict[str, Any] = {"type": "object"}


class SkippedError(Exception):
    """An operation this step does not support; it is skipped with a warning."""


@dataclass
class _Reading:
    root: Mapping[str, Any]
    swagger: bool
    warnings: list[str] = field(default_factory=list)
    used_ids: set[str] = field(default_factory=set)


class SpecValidatorReader:
    def read(self, text: str) -> ParsedApi:
        document = _load(text)
        external = sorted(set(_external_refs(document)))
        if external:
            raise OpenApiInvalidError([f"External $ref is not allowed: {ref}" for ref in external])
        _validate(document)
        reading = _Reading(root=document, swagger="swagger" in document)
        operations = tuple(_operations(reading))
        info = document.get("info") or {}
        return ParsedApi(
            title=str(info.get("title") or ""),
            description=str(info.get("description") or ""),
            server_url=_server_url(document),
            operations=operations,
            warnings=tuple(reading.warnings),
        )


# ---------- loading and validation ----------


def _load(text: str) -> dict[str, Any]:
    try:
        document = json.loads(text)
    except ValueError:
        try:
            document = yaml.safe_load(text)
        except yaml.YAMLError as error:
            raise OpenApiInvalidError(["The document is neither JSON nor YAML."]) from error
    if not isinstance(document, dict):
        raise OpenApiInvalidError(["The document must be a JSON or YAML object."])
    return document


def _external_refs(node: Any) -> Iterator[str]:
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and not ref.startswith("#"):
            yield ref
        for value in node.values():
            yield from _external_refs(value)
    elif isinstance(node, list):
        for value in node:
            yield from _external_refs(value)


def _validate(document: dict[str, Any]) -> None:
    version = str(document.get("openapi") or document.get("swagger") or "")
    if version.startswith("2."):
        validator: Any = OpenAPIV2SpecValidator(document)
    elif version.startswith("3.0"):
        validator = OpenAPIV30SpecValidator(document)
    elif version.startswith("3.1"):
        validator = OpenAPIV31SpecValidator(document)
    else:
        raise OpenApiInvalidError(["Only OpenAPI 2.0 (Swagger), 3.0, and 3.1 are supported."])
    messages = [_message(error) for _, error in zip(range(3), validator.iter_errors(), strict=False)]
    if messages:
        raise OpenApiInvalidError(messages)


def _message(error: Any) -> str:
    where = "/".join(str(p) for p in getattr(error, "absolute_path", ()))
    text = str(getattr(error, "message", error)).splitlines()[0][:300]
    return f"{where}: {text}" if where else text


# ---------- references ----------


def resolve(node: Any, root: Mapping[str, Any], depth: int = 0) -> Any:
    """`node` with every local `$ref` replaced by its target; deeper than `MAX_REF_DEPTH` is an open object."""
    if isinstance(node, list):
        return [resolve(value, root, depth) for value in node]
    if not isinstance(node, dict):
        return node
    ref = node.get("$ref")
    if isinstance(ref, str):
        if depth >= MAX_REF_DEPTH:
            return dict(OPEN_OBJECT)
        return resolve(_pointer(root, ref), root, depth + 1)
    return {key: resolve(value, root, depth) for key, value in node.items()}


def _pointer(root: Mapping[str, Any], ref: str) -> Any:
    target: Any = root
    for part in ref.removeprefix("#").strip("/").split("/"):
        if not part:
            continue
        key = part.replace("~1", "/").replace("~0", "~")
        target = target[int(key)] if isinstance(target, list) else target.get(key, {})
    return target


# ---------- servers ----------


def _server_url(document: Mapping[str, Any]) -> str | None:
    if "swagger" in document:
        host = document.get("host")
        if not host:
            return None
        schemes = document.get("schemes") or ["https"]
        scheme = "https" if "https" in schemes else schemes[0]
        return f"{scheme}://{host}{document.get('basePath') or ''}".rstrip("/")
    servers = document.get("servers") or []
    if not servers:
        return None
    server = servers[0]
    url = str(server.get("url") or "")
    for name, variable in (server.get("variables") or {}).items():
        url = url.replace(f"{{{name}}}", str(variable.get("default", "")))
    return url.rstrip("/") if url.startswith(("http://", "https://")) else None


# ---------- operations ----------


def _operations(reading: _Reading) -> Iterator[Operation]:
    for path, raw_item in (reading.root.get("paths") or {}).items():
        item = resolve(raw_item, reading.root)
        shared = item.get("parameters") or []
        for method in METHODS:
            spec = item.get(method)
            if not isinstance(spec, dict):
                continue
            label = f"{method.upper()} {path}"
            try:
                yield _operation(reading, path, method, spec, shared)
            except SkippedError as error:
                reading.warnings.append(f"Skipped {label}: {error}")


def _operation(reading: _Reading, path: str, method: str, spec: dict[str, Any], shared: list[Any]) -> Operation:
    properties, required, locations = _parameters(reading, _merged(shared, spec.get("parameters") or []))
    body = _body(reading, spec, properties, required)
    operation_id = _unique_id(reading, str(spec.get("operationId") or default_operation_id(method, path)))
    description = str(spec.get("description") or spec.get("summary") or "").strip()
    if not description:
        reading.warnings.append(f"{operation_id} has no description; the model sees only its method and path.")
        description = f"{method.upper()} {path}"
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = sorted(set(required))
    upper = method.upper()
    return Operation(
        operation_id=operation_id,
        method=upper,
        path=path,
        description=description,
        parameters=schema,
        locations=locations,
        body=body,
        hints=_hints(upper, spec),
        public=spec.get("security", reading.root.get("security")) == [],
        fingerprint=fingerprint(upper, path, description, schema),
    )


def default_operation_id(method: str, path: str) -> str:
    """`get_orders_by_id` for `GET /orders/{id}`."""
    parts = [method.lower()]
    for segment in path.strip("/").split("/"):
        if not segment:
            continue
        name = segment[1:-1] if segment.startswith("{") and segment.endswith("}") else segment
        parts.append(f"by_{name}" if segment.startswith("{") else name)
    return re.sub(r"[^a-zA-Z0-9_]+", "_", "_".join(parts)).strip("_")


def _unique_id(reading: _Reading, operation_id: str) -> str:
    candidate, number = operation_id, 2
    while candidate in reading.used_ids:
        candidate, number = f"{operation_id}_{number}", number + 1
    if candidate != operation_id:
        reading.warnings.append(f"Duplicate operationId {operation_id} renamed to {candidate}.")
    reading.used_ids.add(candidate)
    return candidate


def _merged(shared: list[Any], own: list[Any]) -> list[dict[str, Any]]:
    """Path-level parameters overridden by the operation's own, matched by name and location."""
    merged = {(p.get("name"), p.get("in")): p for p in shared if isinstance(p, dict)}
    merged.update({(p.get("name"), p.get("in")): p for p in own if isinstance(p, dict)})
    return list(merged.values())


def _parameters(
    reading: _Reading, parameters: list[dict[str, Any]]
) -> tuple[dict[str, Any], list[str], dict[str, ParameterLocation]]:
    properties: dict[str, Any] = {}
    required: list[str] = []
    locations: dict[str, ParameterLocation] = {}
    for parameter in parameters:
        where = parameter.get("in")
        if where in ("body", "formData"):
            continue
        if where == "cookie":
            raise SkippedError("cookie parameters are not supported")
        name = str(parameter.get("name"))
        properties[name] = _parameter_schema(reading, parameter)
        locations[name] = ParameterLocation(where)
        if parameter.get("required") or where == "path":
            required.append(name)
    return properties, required, locations


def _parameter_schema(reading: _Reading, parameter: dict[str, Any]) -> dict[str, Any]:
    if reading.swagger:
        keys = ("type", "format", "enum", "items", "default", "minimum", "maximum", "pattern")
        schema = {k: parameter[k] for k in keys if k in parameter}
    else:
        schema = dict(parameter.get("schema") or {"type": "string"})
    if parameter.get("description"):
        schema["description"] = str(parameter["description"])
    return schema


def _body(reading: _Reading, spec: dict[str, Any], properties: dict[str, Any], required: list[str]) -> BodyKind | None:
    found = _swagger_body(reading, spec) if reading.swagger else _openapi_body(spec)
    if found is None:
        return None
    kind, schema, needed = found
    properties["body"] = schema
    if needed:
        required.append("body")
    return kind


def _openapi_body(spec: dict[str, Any]) -> tuple[BodyKind, dict[str, Any], bool] | None:
    request = spec.get("requestBody")
    if not isinstance(request, dict):
        return None
    content = request.get("content") or {}
    needed = bool(request.get("required"))
    for media, value in content.items():
        if JSON_TYPE.match(media):
            return BodyKind.JSON, dict((value or {}).get("schema") or OPEN_OBJECT), needed
    if FORM_TYPE in content:
        return BodyKind.FORM, dict((content[FORM_TYPE] or {}).get("schema") or OPEN_OBJECT), needed
    raise SkippedError(f"request bodies of type {', '.join(content) or 'none'} are not supported")


def _swagger_body(reading: _Reading, spec: dict[str, Any]) -> tuple[BodyKind, dict[str, Any], bool] | None:
    parameters = _merged([], spec.get("parameters") or [])
    body = next((p for p in parameters if p.get("in") == "body"), None)
    if body is not None:
        return BodyKind.JSON, dict(body.get("schema") or OPEN_OBJECT), bool(body.get("required"))
    form = [p for p in parameters if p.get("in") == "formData"]
    if not form:
        return None
    consumes = spec.get("consumes") or reading.root.get("consumes") or []
    if any(p.get("type") == "file" for p in form) or "multipart/form-data" in consumes:
        raise SkippedError("multipart and file uploads are not supported")
    properties = {str(p.get("name")): _parameter_schema(reading, p) for p in form}
    needed = [str(p.get("name")) for p in form if p.get("required")]
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if needed:
        schema["required"] = needed
    return BodyKind.FORM, schema, bool(needed)


def _hints(method: str, spec: dict[str, Any]) -> ToolHints:
    consequential = spec.get(CONSEQUENTIAL)
    if isinstance(consequential, bool):
        return ToolHints(read_only=not consequential, destructive=consequential)
    read_only = method in READ_ONLY_METHODS
    return ToolHints(read_only=read_only, destructive=not read_only)


def fingerprint(method: str, path: str, description: str, parameters: Mapping[str, Any]) -> str:
    payload = json.dumps([method, path, description, parameters], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()
