"""The external knowledge contract against a fake service on a mock transport."""

import json
from collections.abc import Callable
from uuid import uuid4

import httpx
import pytest

from adapters.external_knowledge.http_gateway import HttpExternalGateway
from enums.knowledge import IdentityMode
from libs.outbound_http import OutboundRefusedError
from services.external_knowledge.contracts import (
    Asker,
    ExternalApiId,
    ExternalCallError,
    ExternalConnection,
    ExternalQuery,
)

Handler = Callable[[httpx.Request], httpx.Response]
ASKER = Asker(subject="user-1", role_names=("staff",), attributes={"name": "An", "email": "an@example.com"})
QUERY = ExternalQuery(knowledge_id="docs", query="nghỉ phép", top_k=2, score_threshold=0.5)


class MockOutbound:
    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.requests: list[httpx.Request] = []

    def client(self) -> httpx.Client:
        def record(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return self.handler(request)

        return httpx.Client(transport=httpx.MockTransport(record))

    def async_client(self) -> httpx.AsyncClient:
        raise NotImplementedError


def connection(mode: IdentityMode = IdentityMode.ID_AND_ROLES) -> ExternalConnection:
    return ExternalConnection(
        id=ExternalApiId(uuid4()),
        endpoint="https://kb.example.com/api",
        api_key="sk-secret-123",
        identity_mode=mode,
        timeout_seconds=5,
    )


def answer(records: object, status: int = 200) -> Handler:
    return lambda _: httpx.Response(status, json={"records": records})


def test_the_request_follows_the_contract_and_records_are_validated() -> None:
    records = [
        {"content": "Mười hai ngày.", "score": 0.9, "title": "Policy", "metadata": {"page": 3}},
        {"content": "Không điểm"},
        {"content": "Quá cao", "score": 7},
    ]
    outbound = MockOutbound(answer(records))

    found = HttpExternalGateway(outbound).retrieve(connection(), QUERY, ASKER)

    request = outbound.requests[0]
    assert (request.method, str(request.url)) == ("POST", "https://kb.example.com/api/retrieval")
    assert request.headers["Authorization"] == "Bearer sk-secret-123"
    assert json.loads(request.content) == {
        "knowledge_id": "docs",
        "query": "nghỉ phép",
        "retrieval_setting": {"top_k": 2, "score_threshold": 0.5},
        "metadata_condition": None,
        "user": {"id": "user-1", "anonymous": False, "roles": ["staff"]},
    }
    assert [(r.content, r.score, r.title) for r in found] == [
        ("Mười hai ngày.", 0.9, "Policy"),
        ("Không điểm", 0.0, None),
    ]


@pytest.mark.parametrize(
    ("mode", "asker", "user"),
    [
        (IdentityMode.NONE, ASKER, None),
        (
            IdentityMode.FULL,
            ASKER,
            {**{"id": "user-1", "anonymous": False, "roles": ["staff"]}, "attributes": dict(ASKER.attributes)},
        ),
        (IdentityMode.ID_AND_ROLES, Asker(role_names=("guest",)), {"id": None, "anonymous": True, "roles": ["guest"]}),
    ],
)
def test_the_identity_mode_decides_what_is_sent(mode: IdentityMode, asker: Asker, user: dict | None) -> None:
    outbound = MockOutbound(answer([]))

    HttpExternalGateway(outbound).retrieve(connection(mode), QUERY, asker)

    assert json.loads(outbound.requests[0].content).get("user") == user


@pytest.mark.parametrize(
    "handler",
    [
        answer([], status=500),
        lambda _: httpx.Response(200, content=b"not json"),
        lambda _: httpx.Response(200, json={"records": "nope"}),
        answer([{"content": 5}]),
        answer([{"title": "no content"}]),
        lambda _: httpx.Response(302, headers={"Location": "https://evil.example.com/retrieval"}),
    ],
)
def test_answers_outside_the_contract_are_errors_without_the_key(handler: Handler) -> None:
    with pytest.raises(ExternalCallError) as raised:
        HttpExternalGateway(MockOutbound(handler)).retrieve(connection(), QUERY, ASKER)

    assert "sk-secret" not in raised.value.message


def test_a_redirect_is_not_followed() -> None:
    outbound = MockOutbound(lambda _: httpx.Response(307, headers={"Location": "https://evil.example.com/retrieval"}))

    with pytest.raises(ExternalCallError):
        HttpExternalGateway(outbound).retrieve(connection(), QUERY, ASKER)

    assert [str(r.url) for r in outbound.requests] == ["https://kb.example.com/api/retrieval"]


def test_transport_failures_and_blocked_addresses_are_errors() -> None:
    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    def blocked(_: httpx.Request) -> httpx.Response:
        raise OutboundRefusedError("private address")

    for handler in (timeout, blocked):
        with pytest.raises(ExternalCallError):
            HttpExternalGateway(MockOutbound(handler)).retrieve(connection(), QUERY, ASKER)


@pytest.mark.parametrize(
    ("status", "passes"), [(200, True), (400, True), (422, True), (404, False), (401, False), (403, False)]
)
def test_the_probe_fails_only_on_a_missing_path_or_a_refused_key(status: int, passes: bool) -> None:
    outbound = MockOutbound(lambda _: httpx.Response(status, json={}))
    gateway = HttpExternalGateway(outbound)

    if passes:
        gateway.check(connection())
    else:
        with pytest.raises(ExternalCallError):
            gateway.check(connection())
    assert json.loads(outbound.requests[0].content)["query"] == ""
