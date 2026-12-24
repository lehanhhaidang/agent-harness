"""Steps for one outside service each, in a whole run (spec W11-01)."""

from dataclasses import replace
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tests.integration.controllers.test_workflow_chats import World
from tests.integration.controllers.test_workflow_runs import BASE, node
from tests.unit.services.workflows.test_service_steps import Web

CHOICES = "/console/api/workflow-services"


@pytest.fixture
def web() -> Web:
    series = {name: [[1798113600000, 1], [1798117200000, 2]] for name in ("prices", "market_caps", "total_volumes")}
    return Web({"/market_chart": series, "/chart": b"PNG", "/search": {"coins": []}})


@pytest.fixture
def world(client: TestClient, web: Web) -> World:
    world = World(client)
    services: Any = world.services
    resources = replace(services.workflow_resources, http=web)
    steps = replace(services.workflow_runs.steps, resources=resources)
    app: Any = client.app
    app.state.services = replace(
        services, workflow_resources=resources, workflow_runs=replace(services.workflow_runs, steps=steps)
    )
    return world


def test_prices_become_a_chart_that_later_steps_can_send(world: World, web: Web) -> None:
    prices = node("prices", "coingecko", operation="market_chart", coin_id="bitcoin", currency="usd", days="1")
    source = {"node_key": "prices", "port": "out", "path": ["items"]}
    columns = {"mode": "columns", "label_column": "time", "value_columns": "price"}
    chart = node("chart", "quickchart", operation="chart", type="line", source=source, **columns)
    end = node("end", "end", outputs=[{"name": "file", "value": "{{chart.items.0.json.file.name}}"}])
    workflow = world.publish([node("start", "start"), prices, chart, end])

    started = world.client.post(f"{BASE}/{workflow}/runs", json={}, headers=world.csrf)
    assert started.status_code < 300, started.text
    world.work()

    run = world.run(started.json()["run_id"])
    assert (run["status"], run["outputs"]) == ("succeeded", {"file": "chart.png"})
    data = web.sent[-1][3]["chart"]["data"]
    assert (data["labels"][0], data["datasets"][0]["data"]) == ("2026-12-24T12:00:00Z", [1, 2])


def test_the_catalog_describes_the_form(world: World) -> None:
    workflow = world.publish([node("start", "start"), node("end", "end")])
    catalog = world.client.get(f"{BASE}/{workflow}").json()["catalog"]
    [gecko] = [d for d in catalog if d["type"] == "coingecko"]
    assert gecko["service"]["credential"] == "optional"
    assert "market_chart" in [op["name"] for op in gecko["service"]["operations"]]


def test_choices_come_from_the_service(world: World, web: Web) -> None:
    web.answers["/search"] = {"coins": [{"id": "dogecoin", "name": "Dogecoin", "symbol": "DOGE"}]}
    found = world.client.get(f"{CHOICES}/coingecko/choices/coins", params={"q": "doge"})
    assert found.json() == [{"value": "dogecoin", "label": "Dogecoin (DOGE)"}]
    for path, code in (
        ("coingecko/choices/planets", "unknown_lookup"),
        ("send/choices/coins", "unknown_lookup"),
        (f"coingecko/choices/coins?credential_id={uuid4()}", "credential_missing"),
    ):
        refused = world.client.get(f"{CHOICES}/{path}")
        assert (refused.status_code, refused.json()["detail"]["code"]) == (422, code)
