"""Workflows started by a stream of events (spec W11-07): real PostgreSQL and Redis."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from enums.workflows import ListenerStatus
from extensions.application_services import ApplicationServices
from services.workflows.contracts import WorkflowId
from services.workflows.listeners import ListenerState
from tests.integration.controllers.test_workflow_triggers import BASE, graph, published, setup

SSE = {"sse": {"url": "https://a.vn/events"}}


def test_an_event_starts_the_version_that_listens(client: TestClient) -> None:
    csrf, held = setup(client)
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    listeners = services.workflow_listeners
    published(client, csrf, {"webhook": True})
    assert listeners.wanted() == []
    workflow_id = published(client, csrf, SSE)
    [listener] = listeners.wanted()
    assert (str(listener.workflow_id), listener.url, listener.version) == (workflow_id, SSE["sse"]["url"], 1)

    run_id = listeners.receive(listener, '{"price": 5}')
    assert run_id is not None
    run = client.get(f"{BASE}/runs/{run_id}").json()
    assert (run["trigger"], run["version"]) == ("sse", 1)
    assert listeners.receive(listener, "ping") is None

    client.put(f"{BASE}/{workflow_id}/draft", json={"graph": graph({"webhook": True})}, headers=csrf)
    assert listeners.wanted() == [listener]  # a draft changes nothing
    assert client.post(f"{BASE}/{workflow_id}/publish", headers=csrf).status_code == 201
    assert (listeners.wanted(), listeners.receive(listener, "{}")) == ([], None)


def test_a_workflow_that_is_off_does_not_listen(client: TestClient) -> None:
    csrf, _ = setup(client)
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    workflow_id = published(client, csrf, SSE)
    client.put(f"{BASE}/{workflow_id}/enabled", json={"enabled": False}, headers=csrf)
    assert services.workflow_listeners.wanted() == []


def test_how_the_connection_is(client: TestClient) -> None:
    csrf, _ = setup(client)
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    workflow_id = published(client, csrf, SSE)
    url = f"{BASE}/{workflow_id}/listener"
    assert client.get(url).json()["status"] == "off"
    now = datetime(2026, 12, 24, tzinfo=UTC)
    state = ListenerState(ListenerStatus.RETRYING, now, "stream_refused", "HTTP 404", 3)
    services.workflow_listeners.states.put(WorkflowId(workflow_id), state)  # pyrefly: ignore[bad-argument-type]
    found = client.get(url).json()
    assert datetime.fromisoformat(found.pop("since")) == now
    assert found == {"status": "retrying", "code": "stream_refused", "detail": "HTTP 404", "skipped": 3}


def test_start_settings_survive_an_export(client: TestClient) -> None:
    csrf, _ = setup(client)
    start = {"chat": {"history": 5}, **SSE}
    workflow = client.post(BASE, json={"name": "Chatty"}, headers=csrf).json()
    client.put(f"{BASE}/{workflow['id']}/draft", json={"graph": graph(start)}, headers=csrf)
    package = client.get(f"/console/api/workflow-resources/packages/{workflow['id']}").json()
    assert package["dependencies"] == []
    assert package["graph"]["nodes"][0]["settings"] == start
    preview = client.post("/console/api/workflow-resources/preview", json=package, headers=csrf)
    assert preview.status_code == 200, preview.text
