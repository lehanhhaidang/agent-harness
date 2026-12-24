"""Spec AC-03: admins read what people asked an agent."""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, update
from sqlalchemy.orm import Session, sessionmaker

from enums.chat import MessageStatus
from enums.deployments import HIDDEN_DEPLOYMENT_KINDS, DeploymentKind
from models import (
    AppRetrievalSettings,
    Conversation,
    Deployment,
    EndUser,
    Message,
    MessageAttachment,
    TypeBase,
    UploadedFile,
)
from tests.integration.controllers.test_member_role import OWNER, STAFF, sign_in

NOON = datetime(2026, 12, 20, 12, tzinfo=UTC)
NIL = "00000000-0000-0000-0000-000000000000"
SOURCE = {
    "position": 1,
    "knowledge_base_id": NIL,
    "document_name": "Leave.pdf",
    "content": "Leave is 12 days.",
    "score": 0.9,
    "cited": 1,
    "cited_at": [8],
}
CALL = {
    "call_id": "c1",
    "tool": "find_order",
    "arguments": {"order": "A-7"},
    "status": "succeeded",
    "result": "Shipped",
    "latency_ms": 40,
}


class World:
    def __init__(self, client: TestClient, sessions: sessionmaker[Session]) -> None:
        self.client, self.sessions = client, sessions
        client.post("/console/api/setup", json=OWNER)
        self.csrf = sign_in(client, OWNER["email"], OWNER["password"])
        self.workspace = UUID(client.get("/console/api/me").json()["workspace_id"])
        self.app = self.agent("Support")

    def agent(self, name: str) -> UUID:
        return UUID(self.client.post("/console/api/apps", json={"name": name}, headers=self.csrf).json()["id"])

    def add[RowT: TypeBase](self, row: RowT) -> RowT:
        with self.sessions.begin() as session:
            session.add(row)
        return row

    def deployment(self, kind: DeploymentKind, app: UUID | None = None) -> Deployment:
        scope = {"workspace_id": self.workspace, "app_id": app or self.app}
        return self.add(Deployment(**scope, kind=kind, name=f"My {kind.value}", code=f"code-{kind.value}-{app}"[:32]))

    def chat(self, deployment: Deployment, at: datetime = NOON, subject: str = "an", **message: Any) -> str:
        """A conversation of one question, last active at `at`."""
        scope = {"workspace_id": self.workspace, "app_id": deployment.app_id, "deployment_id": deployment.id}
        user = self.add(EndUser(**scope, subject=subject, is_anonymous=False, last_seen_at=at))
        conversation = self.add(Conversation(**scope, end_user_id=user.id, title=message.get("query", "Hello")))
        self.ask(conversation, **message)
        with self.sessions.begin() as session:
            session.execute(update(Conversation).where(Conversation.id == conversation.id).values(updated_at=at))
        return str(conversation.id)

    def ask(self, conversation: Conversation, **message: Any) -> Message:
        scope = {name: getattr(conversation, name) for name in ("workspace_id", "app_id", "deployment_id")}
        given: dict[str, Any] = {"query": "Hello", "status": MessageStatus.SUCCEEDED, "answer": "Hi"} | message
        return self.add(
            Message(**scope, conversation_id=conversation.id, end_user_id=conversation.end_user_id, **given)
        )

    def path(self, conversation: str = "") -> str:
        return f"/console/api/apps/{self.app}/conversations" + (f"/{conversation}" if conversation else "")

    def ids(self, **query: Any) -> list[str]:
        response = self.client.get(self.path(), params=query)
        assert response.status_code == 200, response.text
        return [row["id"] for row in response.json()]


@pytest.fixture
def world(client: TestClient, session_factory: sessionmaker[Session]) -> World:
    return World(client, session_factory)


def test_the_list_shows_who_asked_where_newest_first(world: World) -> None:
    widget, api = world.deployment(DeploymentKind.WIDGET), world.deployment(DeploymentKind.API)
    channel = world.deployment(DeploymentKind.CHANNEL)
    oldest = world.chat(widget, NOON - timedelta(hours=2), "an", variables={"user.name": "An Nguyen"})
    newest = world.chat(channel, NOON, "42")
    middle = world.chat(api, NOON - timedelta(hours=1), "server", status=MessageStatus.FAILED, answer="")

    rows = world.client.get(world.path()).json()

    assert [row["id"] for row in rows] == [newest, middle, oldest]
    assert [row["deployment"]["kind"] for row in rows] == ["channel", "api", "widget"]
    assert [(row["message_count"], row["failed_count"]) for row in rows] == [(1, 0), (1, 1), (1, 0)]
    assert rows[2]["user"] == {"subject": "an", "name": "An Nguyen", "is_anonymous": False}
    assert rows[2]["deployment"] == {"id": str(widget.id), "name": "My widget", "kind": "widget"}


@pytest.mark.parametrize("kind", HIDDEN_DEPLOYMENT_KINDS)
def test_runs_nobody_chatted_in_stay_out(world: World, kind: DeploymentKind) -> None:
    hidden = world.chat(world.deployment(kind))

    assert world.ids() == []
    response = world.client.get(world.path(hidden))
    assert (response.status_code, response.json()["code"]) == (404, "conversation_not_found")


def test_filters_narrow_the_list_alone_and_together(world: World) -> None:
    widget, api = world.deployment(DeploymentKind.WIDGET), world.deployment(DeploymentKind.API)
    early = world.chat(widget, NOON - timedelta(days=1), "a", status=MessageStatus.FAILED)
    late = world.chat(widget, NOON, "b")
    other = world.chat(api, NOON - timedelta(hours=1), "c", status=MessageStatus.FAILED)

    assert world.ids(deployment_id=str(widget.id)) == [late, early]
    assert world.ids(failed=True) == [other, early]
    assert world.ids(since=(NOON - timedelta(hours=1)).isoformat()) == [late, other]
    assert world.ids(until=NOON.isoformat()) == [other, early]
    assert world.ids(deployment_id=str(widget.id), failed=True) == [early]


def test_search_reads_questions_answers_and_users(world: World) -> None:
    widget = world.deployment(DeploymentKind.WIDGET)
    asked = world.chat(widget, NOON, "a", query="Where is my ORDER?")
    answered = world.chat(widget, NOON - timedelta(hours=1), "b", answer="Refunds are 100% free")
    subject = world.chat(widget, NOON - timedelta(hours=2), "customer-7", answer="1000")

    assert world.ids(search=" order ") == [asked]
    assert world.ids(search="refunds") == [answered]
    assert world.ids(search="100%") == [answered]
    assert world.ids(search="customer-7") == [subject]
    assert world.ids(search="nothing like it") == []
    assert world.ids(search="  ") == [asked, answered, subject]


def test_pages_lose_and_repeat_nothing(world: World) -> None:
    widget = world.deployment(DeploymentKind.WIDGET)
    # Pairs share their time, so the id must break the tie.
    made = [world.chat(widget, NOON - timedelta(minutes=at // 2), f"user-{at}") for at in range(12)]

    pages = [world.ids(limit=5)]
    while len(pages[-1]) == 5:
        pages.append(world.ids(limit=5, before=pages[-1][-1]))

    assert [len(page) for page in pages] == [5, 5, 2]
    read = [conversation for page in pages for conversation in page]
    assert len(set(read)) == 12
    assert set(read) == set(made)
    assert world.ids(before=NIL) == []


def test_a_conversation_shows_everything_its_runs_stored(world: World) -> None:
    widget = world.deployment(DeploymentKind.WIDGET)
    scope = {"workspace_id": world.workspace, "app_id": world.app}
    world.add(AppRetrievalSettings(**scope, settings={"show_sources": False}))
    first = world.chat(
        widget,
        answer="12 days.[1]",
        sources=[SOURCE, SOURCE | {"position": 2, "cited": None, "cited_at": []}],
        tool_calls=[CALL],
        model_provider="openai",
        model_name="gpt-test",
        prompt_version=3,
        input_tokens=20,
        output_tokens=5,
        latency_ms=900,
    )
    with world.sessions() as session:
        conversation = session.get_one(Conversation, UUID(first))
    second = world.ask(conversation, query="And this?", status=MessageStatus.FAILED, answer="", error_code="forbidden")
    file = world.add(
        UploadedFile(
            workspace_id=world.workspace,
            storage_key="k",
            name="bill.pdf",
            extension="pdf",
            size_bytes=1,
            content_hash="0",
        )
    )
    world.add(MessageAttachment(**scope, message_id=second.id, file_id=file.id, position=0))

    response = world.client.get(world.path(first))

    assert response.status_code == 200, response.text
    body = response.json()
    answered, failed = body["messages"]
    assert (body["conversation"]["message_count"], body["conversation"]["failed_count"]) == (2, 1)
    assert [(s["position"], s["document_name"]) for s in answered["sources"]] == [(1, "Leave.pdf")]
    assert answered["tool_calls"][0]["arguments"] == {"order": "A-7"}
    assert answered["tool_calls"][0]["result"] == "Shipped"
    assert (answered["model_name"], answered["prompt_version"], answered["latency_ms"]) == ("gpt-test", 3, 900)
    assert (answered["input_tokens"], answered["output_tokens"], answered["attachments"]) == (20, 5, [])
    assert (failed["query"], failed["status"], failed["error_code"]) == ("And this?", "failed", "forbidden")
    assert failed["attachments"] == ["bill.pdf"]


def test_another_agent_does_not_have_the_conversation(world: World) -> None:
    other = world.agent("Sales")
    theirs = world.chat(world.deployment(DeploymentKind.WIDGET, other))

    assert world.ids() == []
    response = world.client.get(world.path(theirs))
    assert (response.status_code, response.json()["code"]) == (404, "conversation_not_found")
    missing = world.client.get(f"/console/api/apps/{NIL}/conversations")
    assert (missing.status_code, missing.json()["code"]) == (404, "app_not_found")


def test_a_member_reads_nothing(world: World) -> None:
    conversation = world.chat(world.deployment(DeploymentKind.WIDGET))
    world.client.post("/console/api/members", json=STAFF, headers=world.csrf)
    sign_in(world.client, STAFF["email"], STAFF["password"])

    refused = [world.client.get(world.path()), world.client.get(world.path(conversation))]

    assert {(response.status_code, response.json()["code"]) for response in refused} == {(403, "forbidden")}


@contextmanager
def counted(engine: Engine) -> Generator[list[str]]:
    statements: list[str] = []

    def count(_c: Any, _cursor: Any, statement: str, *_: Any) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", count)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", count)


def test_a_longer_page_costs_no_more_queries(world: World) -> None:
    widget = world.deployment(DeploymentKind.WIDGET)
    for at in range(10):
        world.chat(widget, NOON - timedelta(minutes=at), f"user-{at}")
    services = world.client.app.state.services  # pyrefly: ignore[missing-attribute]
    with services.conversation_logs.store._sessions() as session:
        engine = session.get_bind()

    with counted(engine) as short:
        assert len(world.ids(limit=1)) == 1
    with counted(engine) as long:
        assert len(world.ids(limit=10)) == 10

    assert short
    assert len(short) == len(long)
