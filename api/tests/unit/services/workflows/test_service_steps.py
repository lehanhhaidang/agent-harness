"""What each service step sends and gives back, on answers recorded from the services (spec W11-01)."""

import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qsl, urlsplit
from uuid import uuid4

import pytest

from enums.workflows import NodeType
from services.workflows.resources import WebResponse
from services.workflows.run_contracts import HttpFailedError, NodeFailedError, RunLimits
from services.workflows.service_steps import lookup_options
from services.workflows.step_contracts import Step, StepTools
from services.workflows.steps import run_step


@dataclass
class Web:
    answers: dict[str, Any] = field(default_factory=dict)
    """By the end of the path."""
    sent: list[tuple[str, str, dict[str, str], Any]] = field(default_factory=list)
    asked: list[list[tuple[str, str]]] = field(default_factory=list)
    """The query of each request, with repeated names."""

    def request(self, method: str, url: str, headers: dict[str, str], body: Any, auth: Any) -> WebResponse:
        del headers, auth
        parts = urlsplit(url)
        self.asked.append(parse_qsl(parts.query))
        self.sent.append((method, parts.path, dict(parse_qsl(parts.query)), body))
        answer = next(value for end, value in self.answers.items() if parts.path.endswith(end))
        if isinstance(answer, list) and answer and isinstance(answer[0], Page):
            answer = answer.pop(0).data
        if isinstance(answer, Exception):
            raise answer
        return WebResponse(200, {}, answer if isinstance(answer, bytes) else json.dumps(answer).encode())


@dataclass
class Page:
    data: Any


@dataclass
class Saved:
    name: str
    data: bytes

    def model_dump(self, mode: str) -> dict[str, Any]:
        del mode
        return {"file_id": "f1", "name": self.name, "size": len(self.data)}


FILE_ID = str(uuid4())


@dataclass
class Resources:
    http: Web
    limits: Any = None

    def save(self, workspace_id: Any, run_id: Any, name: str, data: bytes) -> Saved:
        del workspace_id, run_id
        return Saved(name, data)

    def read(self, workspace_id: Any, key: Any) -> tuple[Saved, bytes]:
        del workspace_id
        assert str(key) == FILE_ID
        return Saved("báo.png", b""), b"PNG"


def run(kind: NodeType, web: Web, scope: dict[str, Any] | None = None, **settings: Any) -> list[dict[str, Any]]:
    resources: Any = Resources(web)
    unused: Any = None
    deps = StepTools(unused, unused, unused, RunLimits(50, 60, 1), resources=resources)
    step = Step(uuid4(), uuid4(), "s", kind, settings, scope or {})  # pyrefly: ignore[bad-argument-type]
    outputs = run_step(step, deps).outputs
    assert outputs["count"] == len(outputs["items"])
    return [row["json"] for row in outputs["items"]]


def gecko(answers: dict[str, Any], **settings: Any) -> tuple[Web, list[dict[str, Any]]]:
    web = Web(answers)
    return web, run(NodeType.COINGECKO, web, **settings)


def test_price() -> None:
    answer = {"bitcoin": {"usd": 48484, "usd_24h_change": 3.6}}
    web, rows = gecko(
        {"/simple/price": answer},
        operation="price",
        coin_ids="bitcoin, ethereum",
        currencies="usd",
        include_24hr_change=True,
    )
    query = {"ids": "bitcoin,ethereum", "vs_currencies": "usd", "include_24hr_change": "true"}
    assert (web.sent, rows) == ([("GET", "/api/v3/simple/price", query, None)], [answer])


def test_price_of_a_contract() -> None:
    web, _ = gecko(
        {"/token_price/ethereum": {}},
        operation="price",
        search_by="contract",
        contract_addresses="0xda",
        currencies="usd",
    )
    assert web.sent[0][2] == {"contract_addresses": "0xda", "vs_currencies": "usd"}


def test_candles_and_charts_have_one_row_per_point() -> None:
    _, rows = gecko(
        {"/coins/bitcoin/ohlc": [[1798113600000, 48207.0, 48397.0, 48192.0, 48273.0]]},
        operation="candlestick",
        coin_id="bitcoin",
        currency="usd",
        days="1",
    )
    assert rows == [
        {"time": "2026-12-24T12:00:00Z", "open": 48207.0, "high": 48397.0, "low": 48192.0, "close": 48273.0}
    ]

    series = {
        name: [[1798113600000, value]] for name, value in (("prices", 1.5), ("market_caps", 2), ("total_volumes", 3))
    }
    _, rows = gecko({"/market_chart": series}, operation="market_chart", coin_id="bitcoin", currency="usd", days="1")
    assert rows == [{"time": "2026-12-24T12:00:00Z", "price": 1.5, "market_cap": 2, "total_volume": 3}]


def test_history_takes_an_ordinary_date() -> None:
    web, rows = gecko(
        {"/history": {"id": "bitcoin"}}, operation="history", coin_id="bitcoin", date="2026-12-20T10:00:00Z"
    )
    assert (web.sent[0][2]["date"], rows) == ("20-12-2026", [{"id": "bitcoin"}])
    with pytest.raises(NodeFailedError, match="invalid_value"):
        gecko({"/history": {}}, operation="history", coin_id="bitcoin", date="yesterday")


def test_markets_stop_at_the_limit_or_read_every_page() -> None:
    web, rows = gecko({"/markets": [{"id": "a"}, {"id": "b"}]}, operation="markets", currency="usd", limit=2)
    assert (web.sent[0][2]["per_page"], len(rows)) == ("2", 2)

    pages = [Page([{"id": str(i)} for i in range(250)]), Page([{"id": "last"}])]
    web, rows = gecko({"/markets": pages}, operation="markets", currency="usd", all=True)
    assert ([sent[2]["page"] for sent in web.sent], len(rows)) == (["1", "2"], 251)


def test_coins_tickers_and_one_coin() -> None:
    _, rows = gecko({"/coins/list": [{"id": str(i)} for i in range(5)]}, operation="coins", limit=3)
    assert len(rows) == 3
    _, rows = gecko({"/tickers": {"tickers": [{"base": "BTC"}]}}, operation="tickers", coin_id="bitcoin")
    assert rows == [{"base": "BTC"}]
    web, _ = gecko({"/coins/bitcoin": {"id": "bitcoin"}}, operation="coin", coin_id="bitcoin", market_data=True)
    assert (web.sent[0][2]["market_data"], web.sent[0][2]["tickers"]) == ("true", "false")


def test_a_value_cannot_change_the_address() -> None:
    web, _ = gecko({"/history": {}}, operation="history", coin_id="../../x?y=1", date="2026-12-20")
    assert web.sent[0][1] == "/api/v3/coins/..%2F..%2Fx%3Fy%3D1/history"


ROWS = {"f": {"items": [{"coin": "bitcoin", "p": 1}, {"coin": "ethereum", "p": 2}]}}
SOURCE = {"node_key": "f", "port": "out", "path": ["items"]}


def test_one_call_per_row() -> None:
    web = Web({"/history": {"ok": True}})
    rows = run(
        NodeType.COINGECKO, web, ROWS, operation="history", source=SOURCE, coin_id="{{item.coin}}", date="2026-12-20"
    )
    assert [sent[1].split("/")[4] for sent in web.sent] == ["bitcoin", "ethereum"]
    assert len(rows) == 2


def test_a_refusal_keeps_the_services_words() -> None:
    error = HttpFailedError("HTTP 429: Rate limit", may_have_acted=False, status=429, retryable=True)
    with pytest.raises(NodeFailedError) as failed:
        gecko({"/coins/list": error}, operation="coins")
    assert (failed.value.code, failed.value.retryable) == ("http_status", True)


# ---------- QuickChart ----------


def chart(scope: dict[str, Any] | None = None, **settings: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    web = Web({"/chart": b"PNG"})
    rows = run(NodeType.QUICKCHART, web, scope, operation="chart", **settings)
    assert len(web.sent) == 1
    return web.sent[0][3], rows


def test_a_chart_from_lists() -> None:
    body, rows = chart(
        type="line", labels="Mon, Tue", data="[1, 2]", label="Price", fill=False, border_color="red", width=800
    )
    assert body["chart"] == {
        "type": "line",
        "data": {
            "labels": ["Mon", "Tue"],
            "datasets": [{"type": "line", "label": "Price", "data": [1, 2], "fill": False, "borderColor": "red"}],
        },
    }
    assert (body["width"], body["height"], body["format"]) == (800, 300, "png")
    assert rows == [{"file": {"file_id": "f1", "name": "chart.png", "size": 3}}]


def test_each_row_is_a_series() -> None:
    scope = {"f": {"items": [{"n": "A", "v": [1, 2]}, {"n": "B", "v": [3, 4]}]}}
    body, rows = chart(
        scope, source=SOURCE, type="bar", labels="x, y", data="{{item.v}}", label="{{item.n}}", horizontal=True
    )
    assert body["chart"]["type"] == "horizontalBar"
    assert body["chart"]["options"]["scales"]["xAxes"][0]["ticks"] == {"beginAtZero": True}
    assert [(d["label"], d["data"]) for d in body["chart"]["data"]["datasets"]] == [("A", [1, 2]), ("B", [3, 4])]
    assert len(rows) == 1


def test_a_chart_from_columns() -> None:
    body, _ = chart(
        ROWS, source=SOURCE, type="line", mode="columns", label_column="coin", value_columns="p", format="svg"
    )
    data = body["chart"]["data"]
    assert (data["labels"], data["datasets"][0]["label"], data["datasets"][0]["data"]) == (
        ["bitcoin", "ethereum"],
        "p",
        [1, 2],
    )
    with pytest.raises(NodeFailedError, match="path_missing"):
        chart(ROWS, source=SOURCE, type="line", mode="columns", label_column="coin", value_columns="nope")


# ---------- lookups ----------


def test_lookups() -> None:
    web: Any = Web({"/search": {"coins": [{"id": "bitcoin", "name": "Bitcoin", "symbol": "BTC"}]}})
    assert lookup_options(NodeType.COINGECKO, "coins", web, None, "bit") == [("bitcoin", "Bitcoin (BTC)")]
    web = Web({"/supported_vs_currencies": ["usd", "eur"]})
    assert lookup_options(NodeType.COINGECKO, "currencies", web, None, "") == [("eur", "EUR"), ("usd", "USD")]
