"""Chat end to end over SSE: real PostgreSQL and Redis Streams, the run executed inline with a scripted model."""

import json
from dataclasses import dataclass, replace
from uuid import UUID

from fastapi.testclient import TestClient

from adapters.agent_runtime.pydantic_ai_runner import PydanticAIChatRunner
from enums.chat import ToolCallStatus
from extensions.application_services import ApplicationServices
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.chat.contracts import RunId, RunnerEvent, TextChunk, ToolCallBegan, ToolCallEnded, ToolCallRecord
from services.chat.service import ChatRunService
from tests.fakes.chat import ScriptedRunner, scripted_model

HOST_ORIGIN = "https://host.example"

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "Owner-password1"}


@dataclass
class InlineQueue:
    """Runs the chat right away in the test process instead of a Celery worker."""

    worker: ChatRunService

    def enqueue(self, run_id: RunId) -> None:
        self.worker.execute(run_id)


def use_scripted_model(client: TestClient, chunks: list[str]) -> None:
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    worker = replace(
        services.chat_runs, model=PydanticAIChatRunner(scripted_model(chunks), GuardedOutboundHttp(OutboundPolicy()))
    )
    chat = replace(services.chat, queue=InlineQueue(worker))
    client.app.state.services = replace(services, chat=chat, chat_runs=worker)  # pyrefly: ignore[missing-attribute]


def ready_app(client: TestClient, *, publish: bool = True) -> dict:
    """An app with OpenAI credentials, a default model, a published prompt, and anonymous access on."""
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}
    client.put(
        "/console/api/providers/openai/credentials", json={"values": {"api_key": "sk-test-000000"}}, headers=csrf
    )
    body = {"name": "Support", "model": {"provider": "openai", "model": "gpt-test"}}
    app = client.post("/console/api/apps", json=body, headers=csrf).json()
    prompt = f"/console/api/apps/{app['id']}/prompt"
    client.put(f"{prompt}/draft", json={"content": "You are a helpful assistant."}, headers=csrf)
    if publish:
        client.post(f"{prompt}/publish", headers=csrf)
    widget = add_widget(client, csrf, app["id"], anonymous_enabled=True, allowed_origins=[HOST_ORIGIN])
    client.cookies.clear()
    return app | {"app_code": widget["code"], "site_key": widget["site_key"]}


def add_widget(client: TestClient, csrf: dict[str, str], app_id: str, **settings: object) -> dict:
    """A widget deployment of the app, turned on, with `settings` (agents start with no deployment, spec AC-02)."""
    base = f"/console/api/apps/{app_id}/deployments"
    created = client.post(base, json={"kind": "widget", "name": "Web widget"}, headers=csrf)
    assert created.status_code == 201, created.text
    patched = client.patch(
        f"/console/api/deployments/{created.json()['id']}", json={"enabled": True, **settings}, headers=csrf
    )
    assert patched.status_code == 200, patched.text
    return patched.json()


def widget_token(client: TestClient, app: dict) -> dict[str, str]:
    request = {
        "app_code": app["app_code"],
        "site_key": app["site_key"],
        "session_id": "browser-1-5f0e2c7a-4b1d-4e8a-9c3f-2d6b",
        "origin": HOST_ORIGIN,
    }
    token = client.post("/widget/api/session/anonymous", json=request).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def sse(text: str) -> list[tuple[str | None, str, dict]]:
    """Parse an SSE body into (id, event, data) tuples."""
    frames = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        frames.append((fields.get("id"), fields["event"], json.loads(fields["data"])))
    return frames


def test_chat_streams_the_answer_and_records_usage(client: TestClient) -> None:
    app = ready_app(client)
    use_scripted_model(client, ["Hello", " from", " the bot"])
    auth = widget_token(client, app)

    response = client.post("/widget/api/chat", json={"query": "Hi"}, headers=auth)

    assert response.headers["content-type"].startswith("text/event-stream")
    frames = sse(response.text)
    events = [event for _, event, _ in frames]
    assert events[:2] == ["ping", "run_started"]
    assert events[-1] == "message_end"
    assert set(events[2:-1]) == {"text_delta"}
    text = "".join(data["text"] for _, event, data in frames if event == "text_delta")
    assert text == "Hello from the bot"
    run_id = frames[1][2]["run_id"]

    after_start = frames[1][0] or ""
    resumed = sse(client.get(f"/widget/api/runs/{run_id}/events", headers=auth | {"Last-Event-ID": after_start}).text)
    assert [event for _, event, _ in resumed] == ["ping", *events[2:]]

    state = client.get(f"/widget/api/runs/{run_id}", headers=auth).json()
    assert (state["status"], state["answer"], state["error_code"]) == ("succeeded", "Hello from the bot", None)


def test_follow_up_in_the_same_conversation(client: TestClient) -> None:
    app = ready_app(client)
    use_scripted_model(client, ["Sure."])
    auth = widget_token(client, app)
    first = sse(client.post("/widget/api/chat", json={"query": "Hi"}, headers=auth).text)
    conversation_id = first[1][2]["conversation_id"]

    second = sse(
        client.post("/widget/api/chat", json={"query": "And?", "conversation_id": conversation_id}, headers=auth).text
    )

    assert second[-1][1] == "message_end"
    assert second[1][2]["conversation_id"] == conversation_id


def test_unpublished_prompt_ends_with_a_not_configured_error(client: TestClient) -> None:
    app = ready_app(client, publish=False)
    use_scripted_model(client, ["never"])
    auth = widget_token(client, app)

    frames = sse(client.post("/widget/api/chat", json={"query": "Hi"}, headers=auth).text)

    assert (frames[-1][1], frames[-1][2]["code"]) == ("error", "not_configured")


def test_runs_of_other_visitors_are_not_readable(client: TestClient) -> None:
    app = ready_app(client)
    use_scripted_model(client, ["Hi"])
    owner = widget_token(client, app)
    run_id = sse(client.post("/widget/api/chat", json={"query": "Hi"}, headers=owner).text)[1][2]["run_id"]
    request = {
        "app_code": app["app_code"],
        "site_key": app["site_key"],
        "session_id": "browser-2-8a1e4f70-2c7a-4b1d-9c3f-5f0e",
        "origin": HOST_ORIGIN,
    }
    stranger = {"Authorization": f"Bearer {client.post('/widget/api/session/anonymous', json=request).json()['token']}"}

    assert client.get(f"/widget/api/runs/{run_id}/events", headers=stranger).json()["code"] == "run_not_found"
    assert client.post(f"/widget/api/runs/{run_id}/stop", headers=stranger).status_code == 404
    assert client.get(f"/widget/api/runs/{run_id}", headers=stranger).status_code == 404
    assert UUID(run_id)


def test_usage_statistics_count_finished_runs(client: TestClient) -> None:
    app = ready_app(client)
    use_scripted_model(client, ["One", " two"])
    auth = widget_token(client, app)
    client.post("/widget/api/chat", json={"query": "Hi"}, headers=auth)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})

    (day,) = client.get(f"/console/api/apps/{app['id']}/usage?days=7").json()

    assert day["messages"] == 1
    assert day["output_tokens"] > 0


def test_tool_calls_are_stored_and_returned_without_arguments(client: TestClient) -> None:
    app = ready_app(client)
    call = ToolCallRecord(
        call_id="c1",
        tool="lookup_order",
        arguments={"order_id": "A1"},
        status=ToolCallStatus.SUCCEEDED,
        result="Order A1 shipped.",
        error_code=None,
        latency_ms=7,
    )
    script: list[RunnerEvent] = [
        TextChunk(text="Checking. "),
        ToolCallBegan(call_id="c1", tool="lookup_order"),
        ToolCallEnded(call_id="c1", tool="lookup_order", status=ToolCallStatus.SUCCEEDED, error_code=None),
        TextChunk(text="It shipped."),
    ]
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    worker = replace(services.chat_runs, model=ScriptedRunner(script=script, tool_calls=(call,)))
    chat = replace(services.chat, queue=InlineQueue(worker))
    client.app.state.services = replace(services, chat=chat, chat_runs=worker)  # pyrefly: ignore[missing-attribute]
    auth = widget_token(client, app)

    frames = sse(client.post("/widget/api/chat", json={"query": "Where is A1?"}, headers=auth).text)

    events = [event for _, event, _ in frames]
    assert events[1:] == [
        "run_started",
        "text_delta",
        "tool_call_started",
        "tool_call_finished",
        "text_delta",
        "message_end",
    ]
    started = next(data for _, event, data in frames if event == "tool_call_started")
    assert "arguments" not in started
    run_id = frames[1][2]["run_id"]
    state = client.get(f"/widget/api/runs/{run_id}", headers=auth).json()
    assert state["answer"] == "Checking. It shipped."
    shown = [{"tool": "lookup_order", "label": None, "status": "succeeded", "refusal": None, "position": 10}]
    assert state["tool_calls"] == shown
    conversation_id = frames[1][2]["conversation_id"]
    history = client.get(f"/widget/api/conversations/{conversation_id}/messages", headers=auth).json()
    assert history["messages"][0]["tool_calls"] == shown
    record = services.chat_runs.runs.load(RunId(UUID(run_id)))
    assert record is not None
    assert record.tool_calls == (replace(call, position=10),)
