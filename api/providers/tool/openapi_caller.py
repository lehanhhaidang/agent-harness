"""`OperationCaller`: one HTTP call for an imported operation or an HTTP tool (spec P3-04, item 7).

Path values are percent-encoded with no safe characters, so a value cannot change the path
(`../admin` stays inside its segment). Requests go through the guarded client, follow redirects
under the outbound policy, and read at most the download cap. Auth is added from stored state
and never appears in the result.
"""

import base64
import json
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

import httpx
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from enums.tools import ApiAuthType, BodyKind, ParameterLocation, ToolErrorCode
from libs.outbound_http import OutboundHttp, OutboundRefusedError
from providers.tool.base import DEFAULT_DOWNLOAD_MAX_BYTES, TRUNCATED_NOTE, download, failure_outcome
from providers.tool.web import USER_AGENT
from services.chat.contracts import ToolCall, ToolOutcome
from services.tools.custom_contracts import ApiAuth, CallTarget, Operation, idempotency_parameter

CALL_TIMEOUT = httpx.Timeout(30.0, connect=5.0)
JSON_TYPES = ("application/json", "+json")


class OpenApiOperationCaller:
    def __init__(self, outbound: OutboundHttp, max_bytes: int = DEFAULT_DOWNLOAD_MAX_BYTES) -> None:
        self._outbound = outbound
        self._max_bytes = max_bytes

    def call(self, target: CallTarget, call: ToolCall) -> ToolOutcome:
        arguments = dict(call.arguments)
        key_name = idempotency_parameter(target.operation)
        if key_name is not None and call.idempotency_key is not None:
            arguments[key_name] = call.idempotency_key
        problem = argument_problem(target.operation.parameters, arguments)
        if problem is not None:
            return ToolOutcome.error(ToolErrorCode.INVALID_ARGUMENTS, f"Invalid arguments: {problem}")
        try:
            with self._outbound.client() as client:
                client.timeout = CALL_TIMEOUT
                client.follow_redirects = True
                request = build_request(client, target, arguments)
                reply = download(client, request, self._max_bytes)
        except (httpx.HTTPError, OutboundRefusedError) as error:
            return failure_outcome(error)
        return _result(reply.response, reply.text(), reply.truncated)


def argument_problem(schema: Mapping[str, Any], arguments: Mapping[str, Any]) -> str | None:
    """The first way `arguments` break the operation's schema, or None. Unknown arguments are refused."""
    strict = {**schema, "additionalProperties": False}
    try:
        error = next(Draft202012Validator(strict).iter_errors(dict(arguments)), None)
    except SchemaError:
        return None
    if error is None:
        return None
    where = "/".join(str(p) for p in error.absolute_path)
    return f"{where}: {error.message}" if where else error.message


def build_request(client: httpx.Client, target: CallTarget, arguments: Mapping[str, Any]) -> httpx.Request:
    operation = target.operation
    path = operation.path
    params: dict[str, str] = dict(target.fixed_query)
    headers = {"User-Agent": USER_AGENT, **target.fixed_headers}
    for name, location in operation.locations.items():
        if name not in arguments:
            continue
        value = _text(arguments[name])
        if location is ParameterLocation.PATH:
            path = path.replace(f"{{{name}}}", quote(value, safe=""))
        elif location is ParameterLocation.QUERY:
            params[name] = value
        else:
            headers[name] = value
    if not operation.public:
        _authenticate(target.auth, headers, params)
    url = f"{target.server_url.rstrip('/')}/{path.lstrip('/')}"
    body = arguments.get("body")
    if operation.body is BodyKind.JSON and body is not None:
        return client.build_request(
            operation.method,
            url,
            params=params,
            headers={**headers, "Content-Type": "application/json"},
            content=json.dumps(body),
        )
    if operation.body is BodyKind.FORM and isinstance(body, dict):
        return client.build_request(
            operation.method, url, params=params, headers=headers, data={k: _text(v) for k, v in body.items()}
        )
    return client.build_request(operation.method, url, params=params, headers=headers)


def _authenticate(auth: ApiAuth, headers: dict[str, str], params: dict[str, str]) -> None:
    if auth.type is ApiAuthType.BEARER:
        headers["Authorization"] = f"Bearer {auth.value}"
    elif auth.type is ApiAuthType.BASIC:
        token = base64.b64encode(f"{auth.username}:{auth.value}".encode()).decode()
        headers["Authorization"] = f"Basic {token}"
    elif auth.type is ApiAuthType.API_KEY and auth.location is ParameterLocation.QUERY:
        params[auth.name] = auth.value
    elif auth.type is ApiAuthType.API_KEY:
        headers[auth.name] = auth.value


def _text(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, dict | list):
        return json.dumps(value)
    return str(value)


def _result(response: httpx.Response, text: str, truncated: bool) -> ToolOutcome:
    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
    note = TRUNCATED_NOTE if truncated else ""
    status = f"Status: {response.status_code}"
    if not text:
        return ToolOutcome.ok(status)
    if any(marker in content_type for marker in JSON_TYPES) and not truncated:
        try:
            return ToolOutcome.ok(f"{status}\n\n{json.dumps(json.loads(text), indent=2, ensure_ascii=False)}")
        except ValueError:
            return ToolOutcome.ok(f"{status}\n\n{text}")
    if content_type.startswith("text/") or "json" in content_type or "xml" in content_type or not content_type:
        return ToolOutcome.ok(f"{status}\n\n{text}{note}")
    return ToolOutcome.error(
        ToolErrorCode.UNSUPPORTED_CONTENT, f"{status}. The response is {content_type}, which is not text."
    )


def operation_summary(operation: Operation) -> str:
    """How the model sees an operation: its description, then the method and path."""
    return f"{operation.description}\n\n{operation.method} {operation.path}"
