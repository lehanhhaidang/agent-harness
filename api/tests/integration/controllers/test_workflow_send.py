"""The Send message node end to end (spec P4-08, part B): real PostgreSQL, a fake platform, inline workers."""

from dataclasses import replace
from itertools import pairwise
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from adapters.workflows.steps import ConnectionWorkflowChannels
from extensions.application_services import ApplicationServices
from services.channels.contracts import ChannelSendError, LinkButton, OutgoingMessage
from services.providers.contracts import CredentialValues
from services.workflows.run_contracts import WorkflowRunId
from tests.fakes.channels import FakeChannelCatalog, FakeChannelPlugin
from tests.integration.controllers.test_workflow_runs import BASE, by_key, confirmed, edge, node, setup

CONNECTIONS = "/console/api/connections"
DUE: list[WorkflowRunId] = []
"""Runs whose retry wait has passed, continued by `run` once the worker let go of them."""


def with_platform(client: TestClient, csrf: dict[str, str]) -> tuple[FakeChannelPlugin, str, list[float]]:
    """A fake platform behind the connections and the Send node; a retry is due at once and records its wait."""
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    plugin, waits = FakeChannelPlugin(), []
    connections = replace(services.connections, catalog=FakeChannelCatalog(plugin))
    worker = services.workflow_runs
    DUE.clear()

    def later(run_id: WorkflowRunId, seconds: float) -> None:
        waits.append(seconds)
        DUE.append(run_id)

    steps = replace(worker.steps, channels=ConnectionWorkflowChannels(connections), later=later)
    worker = replace(worker, steps=steps)
    worker.queue.worker = worker  # pyrefly: ignore[missing-attribute]
    client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
        services, connections=connections, workflow_runs=worker
    )
    body = {"channel": "fakechat", "name": "News bot", "credentials": {"token": "good-news-0123456789"}}
    connection = client.post(CONNECTIONS, json=body, headers=csrf).json()
    return plugin, connection["id"], waits


def run(client: TestClient, csrf: dict[str, str], workflow_id: str) -> dict:
    started = confirmed(client, csrf, workflow_id)
    assert started.status_code == 202, started.text
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    while DUE:
        services.workflow_runs.advance(DUE.pop(0))
    return client.get(f"{BASE}/runs/{started.json()['run_id']}").json()


def send_workflow(client: TestClient, csrf: dict[str, str], connection_id: str, **send: Any) -> str:
    settings = {"connection_id": connection_id, "chat": "@news", "message": "{{summary.text}}"} | send
    nodes = [
        node("start", "start"),
        node("summary", "template", text="Gold is up"),
        node("post", "send", **settings),
        node("end", "end", outputs=[{"name": "ids", "value": "{{post.message_ids}}"}]),
    ]
    edges = [edge("start", "summary"), edge("summary", "post"), edge("post", "end")]
    created = client.post(BASE, json={"name": f"News {uuid4().hex[:6]}"}, headers=csrf).json()
    saved = client.put(
        f"{BASE}/{created['id']}/draft", json={"graph": {"version": 1, "nodes": nodes, "edges": edges}}, headers=csrf
    )
    assert saved.json()["problems"] == [], saved.json()
    return created["id"]


def test_a_run_sends_the_message_and_outputs_its_ids(client: TestClient) -> None:
    csrf, _ = setup(client, ["unused"])
    plugin, connection_id, _ = with_platform(client, csrf)

    result = run(client, csrf, send_workflow(client, csrf, connection_id))

    assert result["status"] == "succeeded", result
    assert plugin.sent == [("@news", "md:Gold is up")]
    assert by_key(result)["post"]["outputs"]["message_ids"] == ["1"]
    plain = run(client, csrf, send_workflow(client, csrf, connection_id, format="plain"))
    assert (plain["status"], plugin.sent[-1]) == ("succeeded", ("@news", "Gold is up"))
    run(client, csrf, send_workflow(client, csrf, connection_id, mention_everyone=True))
    assert plugin.everyone == [False, False, True]


def test_temporary_failures_wait_and_retry_without_sending_twice(client: TestClient) -> None:
    csrf, _ = setup(client, ["unused"])
    plugin, connection_id, waits = with_platform(client, csrf)
    plugin.failures = [ChannelSendError("temporary", "no route"), ChannelSendError("temporary", "busy", 90)]

    result = run(client, csrf, send_workflow(client, csrf, connection_id))

    assert result["status"] == "succeeded", result
    assert (waits, len(plugin.sent)) == ([10, 90], 1)
    assert [a["error"] for a in by_key(result)["post"]["outputs"]["attempts"]] == ["no route", "busy"]


def test_a_refusal_fails_the_node_at_once_with_its_reason(client: TestClient) -> None:
    csrf, _ = setup(client, ["unused"])
    plugin, connection_id, waits = with_platform(client, csrf)
    plugin.failures = [ChannelSendError("refused", "The bot cannot write to this chat.")]

    result = run(client, csrf, send_workflow(client, csrf, connection_id))

    post = by_key(result)["post"]
    assert (result["status"], post["error_code"], waits) == ("failed", "send_refused", [])
    assert "cannot write" in post["error_message"]


def test_too_many_temporary_failures_fail_the_node(client: TestClient) -> None:
    csrf, _ = setup(client, ["unused"])
    plugin, connection_id, waits = with_platform(client, csrf)
    plugin.failures = [ChannelSendError("temporary", "down")] * 4

    result = run(client, csrf, send_workflow(client, csrf, connection_id))

    assert (result["status"], by_key(result)["post"]["error_code"], waits) == ("failed", "send_failed", [10, 60, 300])


def test_a_workflow_that_sends_uses_the_connection(client: TestClient) -> None:
    csrf, _ = setup(client, ["unused"])
    _, connection_id, _ = with_platform(client, csrf)
    send_workflow(client, csrf, connection_id)

    [listed] = client.get(CONNECTIONS).json()
    refused = client.delete(f"{CONNECTIONS}/{connection_id}", headers=csrf)
    chats = client.get(f"{CONNECTIONS}/{connection_id}/chats").json()

    assert [u["kind"] for u in listed["used_by"]] == ["workflow"]
    assert listed["used_by"][0]["name"].startswith("News ")
    assert (refused.status_code, refused.json()["code"]) == (409, "connection_in_use")
    assert chats == [{"id": "42", "title": "Dang", "kind": "private", "username": "dang"}]


def test_a_missing_connection_fails_the_node(client: TestClient) -> None:
    csrf, _ = setup(client, ["unused"])
    with_platform(client, csrf)

    result = run(client, csrf, send_workflow(client, csrf, "00000000-0000-0000-0000-000000000000"))

    assert by_key(result)["post"]["error_code"] == "connection_not_found"


def file_workflow(client: TestClient, csrf: dict[str, str], connection_id: str, file: str, **send: Any) -> str:
    nodes = [
        node("start", "start"),
        node("summary", "template", text="Gold"),
        node("make", "convert_to_file", format="md", text="# {{summary.text}}", filename="{{summary.text}}.md"),
        node("post", "send", connection_id=connection_id, chat="@news", message="See the file", file=file, **send),
        node("end", "end"),
    ]
    edges = [edge(a["key"], b["key"]) for a, b in pairwise(nodes)]
    created = client.post(BASE, json={"name": f"Files {uuid4().hex[:6]}"}, headers=csrf).json()
    graph = {"version": 1, "nodes": nodes, "edges": edges}
    saved = client.put(f"{BASE}/{created['id']}/draft", json={"graph": graph}, headers=csrf)
    assert saved.json()["problems"] == [], saved.json()
    return created["id"]


@pytest.mark.parametrize("file", ["{{make.items}}", "{{make.items.0.json.file}}"])
def test_text_becomes_a_markdown_file_sent_after_the_message(client: TestClient, file: str) -> None:
    csrf, _ = setup(client, ["unused"])
    plugin, connection_id, _ = with_platform(client, csrf)

    result = run(client, csrf, file_workflow(client, csrf, connection_id, file))

    assert result["status"] == "succeeded", result
    assert plugin.sent == [("@news", "md:See the file"), ("@news", "")]
    assert plugin.files == [("Gold.md", b"# Gold")]
    assert by_key(result)["post"]["outputs"]["message_ids"] == ["1", "2"]


def test_a_file_that_fails_for_now_is_retried_without_repeating_the_message(client: TestClient) -> None:
    csrf, _ = setup(client, ["unused"])
    plugin, connection_id, waits = with_platform(client, csrf)
    send = plugin.send

    def busy_once(credentials: CredentialValues, chat: str, message: OutgoingMessage) -> str:
        if message.file is not None and not waits:
            raise ChannelSendError("temporary", "busy")
        return send(credentials, chat, message)

    plugin.send = busy_once  # pyrefly: ignore[bad-assignment]

    result = run(client, csrf, file_workflow(client, csrf, connection_id, "{{make.items}}"))

    assert (result["status"], waits) == ("succeeded", [10])
    assert (len(plugin.sent), len(plugin.files)) == (2, 1)


def test_something_that_is_not_a_file_sends_nothing(client: TestClient) -> None:
    csrf, _ = setup(client, ["unused"])
    plugin, connection_id, _ = with_platform(client, csrf)

    result = run(client, csrf, file_workflow(client, csrf, connection_id, "{{summary.text}}"))

    assert (by_key(result)["post"]["error_code"], plugin.sent) == ("file_required", [])


def test_buttons_take_variables_and_a_quiet_message_stays_quiet(client: TestClient) -> None:
    csrf, _ = setup(client, ["unused"])
    plugin, connection_id, _ = with_platform(client, csrf)
    buttons = [[{"text": "{{summary.text}}", "url": "https://example.com/gold?q={{start.trigger}}"}]]

    result = run(client, csrf, send_workflow(client, csrf, connection_id, buttons=buttons, silent=True))

    assert result["status"] == "succeeded", result
    [message] = plugin.messages
    assert (message.buttons, message.silent) == (
        ((LinkButton("Gold is up", "https://example.com/gold?q=test"),),),
        True,
    )


def test_a_bad_button_or_photo_sends_nothing(client: TestClient) -> None:
    csrf, _ = setup(client, ["unused"])
    plugin, connection_id, _ = with_platform(client, csrf)
    bad = [[{"text": "Open", "url": "{{summary.text}}"}]]

    button = run(client, csrf, send_workflow(client, csrf, connection_id, buttons=bad))
    photo = run(client, csrf, file_workflow(client, csrf, connection_id, "{{make.items}}", file_as="photo"))

    codes = [by_key(r)["post"]["error_code"] for r in (button, photo)]
    assert (codes, plugin.sent) == (["button_invalid", "photo_invalid"], [])


def test_a_caption_and_its_file_are_one_message(client: TestClient) -> None:
    csrf, _ = setup(client, ["unused"])
    plugin, connection_id, _ = with_platform(client, csrf)

    result = run(client, csrf, file_workflow(client, csrf, connection_id, "{{make.items}}", caption=True))

    assert result["status"] == "succeeded", result
    assert (plugin.sent, plugin.files) == ([("@news", "md:See the file")], [("Gold.md", b"# Gold")])


def test_an_edit_replaces_the_message_and_is_retried_after_a_timeout(client: TestClient) -> None:
    csrf, _ = setup(client, ["unused"])
    plugin, connection_id, waits = with_platform(client, csrf)
    plugin.failures = [ChannelSendError("temporary", "no answer")]

    result = run(client, csrf, send_workflow(client, csrf, connection_id, operation="edit", message_id="77"))

    assert result["status"] == "succeeded", result
    assert (plugin.replaced, plugin.sent, waits) == ([("@news", "77", "md:Gold is up")], [], [10])
    assert by_key(result)["post"]["outputs"]["message_ids"] == ["77"]


def test_an_edit_that_does_not_fit_or_names_no_message_changes_nothing(client: TestClient) -> None:
    csrf, _ = setup(client, ["unused"])
    plugin, connection_id, _ = with_platform(client, csrf)
    edit = {"operation": "edit", "message_id": "77"}

    long = run(client, csrf, send_workflow(client, csrf, connection_id, **edit, message="x" * 200))
    nameless = run(
        client,
        csrf,
        send_workflow(client, csrf, connection_id, **{**edit, "message_id": "{{start.trigger}}{{start.body.id}}"}),
    )

    assert by_key(long)["post"]["error_code"] == "message_too_long"
    assert by_key(nameless)["post"]["status"] == "failed"
    assert plugin.replaced == []
