"""CoinGecko's public API: https://docs.coingecko.com/v3.0.1/reference/endpoint-overview"""

from collections.abc import Iterable, Iterator, Sequence
from typing import Any

from services.workflows.integrations.base import Api, Call, Choice, Integration, Row, at, iso, moment

MARKETS_PAGE, TICKERS_PAGE = 250, 100


def _place(call: Call) -> str:
    """The address of one coin, by its id or by the contract of its token."""
    if call.values.get("search_by") == "contract":
        return f"{at('coins', call.values['platform'])}{at('contract', call.values['contract_address'])}"
    return at("coins", call.values["coin_id"])


def _price(call: Call) -> Iterable[Row]:
    extras = ("include_24hr_change", "include_24hr_vol", "include_last_updated_at", "include_market_cap")
    query = {"vs_currencies": call.values["currencies"], **call.given(*extras)}
    if call.values["search_by"] == "contract":
        query["contract_addresses"] = call.values["contract_addresses"]
        return [call.api.get(at("simple", "token_price", call.values["platform"]), query)]
    return [call.api.get("/simple/price", {"ids": call.values["coin_ids"], **query})]


def _range(call: Call) -> dict[str, Any]:
    return {"vs_currency": call.values["currency"], "days": call.values["days"]}


def _candlestick(call: Call) -> Iterable[Row]:
    for time, *prices in call.api.get(f"{_place(call)}/ohlc", _range(call)):
        yield {"time": iso(time), **dict(zip(("open", "high", "low", "close"), prices, strict=True))}


def _market_chart(call: Call) -> Iterable[Row]:
    found = call.api.get(f"{_place(call)}/market_chart", _range(call))
    series = zip(found["prices"], found["market_caps"], found["total_volumes"], strict=False)
    for (time, price), (_, cap), (_, volume) in series:
        yield {"time": iso(time), "price": price, "market_cap": cap, "total_volume": volume}


def _markets(call: Call) -> Iterable[Row]:
    size = min(call.page_size or MARKETS_PAGE, MARKETS_PAGE)
    given = call.given("ids", "category", "order", "price_change_percentage", "sparkline")
    query = {"vs_currency": call.values["currency"], "per_page": size, **given}
    return call.first(_pages(call, "/coins/markets", query, size))


def _pages(call: Call, path: str, query: dict[str, Any], size: int, inside: str | None = None) -> Iterator[Row]:
    page = 1
    while True:
        found = call.api.get(path, {**query, "page": page})
        rows = found[inside] if inside else found
        yield from rows
        if len(rows) < size:
            return
        page += 1


def _coin(call: Call) -> Iterable[Row]:
    shown = ("market_data", "tickers", "community_data", "developer_data", "localization", "sparkline")
    return [call.api.get(_place(call), {**dict.fromkeys(shown, False), **call.given(*shown)})]


def _coins(call: Call) -> Iterable[Row]:
    return call.first(call.api.get("/coins/list"))


def _history(call: Call) -> Iterable[Row]:
    day = moment("date", call.values["date"]).strftime("%d-%m-%Y")
    return [call.api.get(f"{_place(call)}/history", {"date": day, **call.given("localization")})]


def _tickers(call: Call) -> Iterable[Row]:
    query = call.given("exchange_ids", "order", "include_exchange_logo")
    return call.first(_pages(call, f"{_place(call)}/tickers", query, TICKERS_PAGE, "tickers"))


def _find_coins(api: Api, text: str, _: Sequence[str]) -> Iterable[Choice]:
    found = api.get("/search", {"query": text or "bitcoin"})["coins"]
    return [(coin["id"], f"{coin['name']} ({coin['symbol']})") for coin in found]


def _currencies(api: Api, text: str, _: Sequence[str]) -> Iterable[Choice]:
    return [(code, code.upper()) for code in sorted(api.get("/simple/supported_vs_currencies")) if text.lower() in code]


def _exchanges(api: Api, text: str, _: Sequence[str]) -> Iterable[Choice]:
    return [(e["id"], e["name"]) for e in api.get("/exchanges/list") if text.lower() in e["name"].lower()]


COINGECKO = Integration(
    "https://api.coingecko.com/api/v3",
    {
        "price": _price,
        "candlestick": _candlestick,
        "market_chart": _market_chart,
        "markets": _markets,
        "coin": _coin,
        "coins": _coins,
        "history": _history,
        "tickers": _tickers,
    },
    {"coins": _find_coins, "currencies": _currencies, "exchanges": _exchanges},
)
