"""Calling an imported operation or an HTTP tool (spec P3-04, item 7)."""

import base64
import json
from dataclasses import replace

import httpx
import pytest

from enums.tools import ApiAuthType, BodyKind, ParameterLocation, ToolErrorCode
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from providers.tool.openapi_caller import OpenApiOperationCaller
from services.chat.contracts import ToolCall
from services.tools.contracts import ToolHints
from services.tools.custom_contracts import ApiAuth, CallTarget, Operation, model_parameters
from tests.fakes.tools import MockOutbound

GET_ORDER = Operation(
    operation_id="getOrder",
    method="GET",
    path="/orders/{id}",
    description="Get an order",
    parameters={
        "type": "object",
        "properties": {"id": {"type": "string"}, "expand": {"type": "boolean"}, "X-Trace": {"type": "string"}},
        "required": ["id"],
    },
    locations={"id": ParameterLocation.PATH, "expand": ParameterLocation.QUERY, "X-Trace": ParameterLocation.HEADER},
    body=None,
    hints=ToolHints(read_only=True),
    public=False,
    fingerprint="f",
)
CREATE = Operation(
    operation_id="create",
    method="POST",
    path="/orders",
    description="Create",
    parameters={"type": "object", "properties": {"body": {"type": "object"}}, "required": ["body"]},
    locations={},
    body=BodyKind.JSON,
    hints=ToolHints(destructive=True),
    public=False,
    fingerprint="g",
)


def call(arguments: dict) -> ToolCall:
    return ToolCall(call_id="c1", arguments=arguments)


def target(operation: Operation = GET_ORDER, auth: ApiAuth | None = None, **extra) -> CallTarget:
    return CallTarget(server_url="https://api.example.com/v1/", operation=operation, auth=auth or ApiAuth(), **extra)


def ok(body: object = None, status: int = 200) -> MockOutbound:
    return MockOutbound(lambda _: httpx.Response(status, json=body if body is not None else {"ok": True}))


def test_builds_the_url_with_encoded_path_values_query_and_headers() -> None:
    outbound = ok()

    OpenApiOperationCaller(outbound).call(target(), call({"id": "../admin?x=1", "expand": True, "X-Trace": "t1"}))

    [sent] = outbound.requests
    assert sent.url.raw_path == b"/v1/orders/..%2Fadmin%3Fx%3D1?expand=true"
    assert sent.headers["x-trace"] == "t1"


def test_returns_status_and_pretty_json_even_for_errors() -> None:
    result = OpenApiOperationCaller(ok({"error": "missing"}, status=404)).call(target(), call({"id": "A1"}))

    assert result.error_code is None
    assert result.text == 'Status: 404\n\n{\n  "error": "missing"\n}'


def test_sends_a_json_body() -> None:
    outbound = ok()

    OpenApiOperationCaller(outbound).call(target(CREATE), call({"body": {"sku": "A1", "qty": 2}}))

    [sent] = outbound.requests
    assert sent.method == "POST"
    assert sent.headers["content-type"] == "application/json"
    assert json.loads(sent.content) == {"sku": "A1", "qty": 2}


def test_sends_a_form_body() -> None:
    login = Operation(
        operation_id="login",
        method="POST",
        path="/login",
        description="Log in",
        parameters={"type": "object", "properties": {"body": {"type": "object"}}},
        locations={},
        body=BodyKind.FORM,
        hints=ToolHints(destructive=True),
        public=True,
        fingerprint="h",
    )
    outbound = ok()

    OpenApiOperationCaller(outbound).call(target(login), call({"body": {"user": "an", "remember": True}}))

    assert outbound.requests[0].content == b"user=an&remember=true"


@pytest.mark.parametrize(
    ("auth", "header", "query"),
    [
        (ApiAuth(ApiAuthType.BEARER, value="tok-123"), ("authorization", "Bearer tok-123"), None),
        (
            ApiAuth(ApiAuthType.BASIC, username="an", value="pw"),
            ("authorization", "Basic " + base64.b64encode(b"an:pw").decode()),
            None,
        ),
        (ApiAuth(ApiAuthType.API_KEY, ParameterLocation.HEADER, "X-Api-Key", "k-1"), ("x-api-key", "k-1"), None),
        (ApiAuth(ApiAuthType.API_KEY, ParameterLocation.QUERY, "key", "k-2"), None, ("key", "k-2")),
    ],
)
def test_adds_auth_and_keeps_it_out_of_the_result(auth, header, query) -> None:
    outbound = ok({"echo": "fine"})

    result = OpenApiOperationCaller(outbound).call(target(auth=auth), call({"id": "A1"}))

    [sent] = outbound.requests
    if header:
        assert sent.headers[header[0]] == header[1]
    if query:
        assert sent.url.params[query[0]] == query[1]
    assert auth.value not in result.text


def test_a_public_operation_gets_no_auth() -> None:
    outbound = ok()
    public = replace(GET_ORDER, public=True)

    OpenApiOperationCaller(outbound).call(target(public, ApiAuth(ApiAuthType.BEARER, value="tok")), call({"id": "A"}))

    assert "authorization" not in outbound.requests[0].headers


def test_fixed_headers_and_query_are_sent() -> None:
    outbound = ok()

    OpenApiOperationCaller(outbound).call(
        target(fixed_headers={"X-Team": "ops"}, fixed_query={"v": "2"}), call({"id": "A"})
    )

    sent = outbound.requests[0]
    assert (sent.headers["x-team"], sent.url.params["v"]) == ("ops", "2")


@pytest.mark.parametrize("arguments", [{}, {"id": 5}, {"id": "A", "admin": True}])
def test_arguments_outside_the_schema_are_invalid(arguments) -> None:
    outbound = ok()

    result = OpenApiOperationCaller(outbound).call(target(), call(arguments))

    assert result.error_code == ToolErrorCode.INVALID_ARGUMENTS
    assert outbound.requests == []


def test_binary_responses_are_unsupported_and_text_is_returned_as_is() -> None:
    binary = MockOutbound(lambda _: httpx.Response(200, content=b"\x89PNG", headers={"content-type": "image/png"}))
    text = MockOutbound(lambda _: httpx.Response(200, text="plain", headers={"content-type": "text/plain"}))

    assert (
        OpenApiOperationCaller(binary).call(target(), call({"id": "A"})).error_code == ToolErrorCode.UNSUPPORTED_CONTENT
    )
    assert OpenApiOperationCaller(text).call(target(), call({"id": "A"})).text == "Status: 200\n\nplain"


def test_an_internal_server_is_blocked() -> None:
    internal = CallTarget(server_url="http://169.254.169.254", operation=GET_ORDER, auth=ApiAuth())

    result = OpenApiOperationCaller(GuardedOutboundHttp(OutboundPolicy())).call(internal, call({"id": "A"}))

    assert result.error_code == ToolErrorCode.BLOCKED_ADDRESS


def test_a_declared_idempotency_header_is_filled_by_us_and_hidden_from_the_model() -> None:
    schema = {
        "type": "object",
        "properties": {"body": {"type": "object"}, "Idempotency-Key": {"type": "string"}},
        "required": ["body", "Idempotency-Key"],
    }
    pay = replace(CREATE, parameters=schema, locations={"Idempotency-Key": ParameterLocation.HEADER})
    outbound = ok()

    OpenApiOperationCaller(outbound).call(target(pay), replace(call({"body": {}}), idempotency_key="run:c1"))

    assert outbound.requests[0].headers["idempotency-key"] == "run:c1"
    assert model_parameters(pay) == {**schema, "properties": {"body": {"type": "object"}}, "required": ["body"]}
    assert model_parameters(CREATE) == CREATE.parameters
