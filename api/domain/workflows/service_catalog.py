"""The services steps can use, with their operations and fields (spec W11-01)."""

from collections.abc import Mapping

from domain.workflows.definition import Definition
from domain.workflows.service_nodes import CredentialUse, FieldKind, Service, ServiceField, ServiceOperation
from enums.workflows import NodeType

TEXT, NUMBER, FLAG, CHOICE, LIST, JSON, DATE = (
    FieldKind.TEXT,
    FieldKind.NUMBER,
    FieldKind.FLAG,
    FieldKind.CHOICE,
    FieldKind.LIST,
    FieldKind.JSON,
    FieldKind.DATE,
)


def _flags(*names: str) -> tuple[ServiceField, ...]:
    return tuple(ServiceField(name, FLAG, advanced=True) for name in names)


def _up_to(limit: int = 100) -> tuple[ServiceField, ...]:
    """How many results: all of them, or the first ones."""
    return (
        ServiceField("all", FLAG, default=False),
        ServiceField("limit", NUMBER, default=limit, low=1, shown={"all": (False,)}),
    )


# ---------- CoinGecko ----------

_BY_ID, _BY_CONTRACT = {"search_by": ("id",)}, {"search_by": ("contract",)}
_SEARCH_BY = ServiceField("search_by", CHOICE, default="id", choices=("id", "contract"))
_PLATFORM = ServiceField("platform", required=True, default="ethereum", shown=_BY_CONTRACT)
_CONTRACT = ServiceField("contract_address", required=True, shown=_BY_CONTRACT)
_COIN = ServiceField("coin_id", required=True, lookup="coins")
_COIN_BY_ID = ServiceField("coin_id", required=True, lookup="coins", shown=_BY_ID)
_CURRENCY = ServiceField("currency", required=True, default="usd", lookup="currencies")
_DAYS = ServiceField(
    "days", CHOICE, required=True, default="1", choices=("1", "7", "14", "30", "90", "180", "365", "max")
)

COINGECKO = Service(
    credential=CredentialUse.OPTIONAL,
    operations=(
        ServiceOperation(
            "price",
            (
                _SEARCH_BY,
                ServiceField("coin_ids", LIST, required=True, lookup="coins", shown=_BY_ID),
                _PLATFORM,
                ServiceField("contract_addresses", LIST, required=True, shown=_BY_CONTRACT),
                ServiceField("currencies", LIST, required=True, lookup="currencies"),
                *_flags("include_24hr_change", "include_24hr_vol", "include_last_updated_at", "include_market_cap"),
            ),
        ),
        ServiceOperation("candlestick", (_COIN, _CURRENCY, _DAYS)),
        ServiceOperation("market_chart", (_SEARCH_BY, _COIN_BY_ID, _PLATFORM, _CONTRACT, _CURRENCY, _DAYS)),
        ServiceOperation(
            "markets",
            (
                _CURRENCY,
                *_up_to(),
                ServiceField("ids", LIST, lookup="coins", advanced=True),
                ServiceField("category", advanced=True),
                ServiceField(
                    "order",
                    CHOICE,
                    advanced=True,
                    choices=(
                        "market_cap_desc",
                        "market_cap_asc",
                        "volume_desc",
                        "volume_asc",
                        "id_asc",
                        "id_desc",
                        "gecko_desc",
                        "gecko_asc",
                    ),
                ),
                ServiceField("price_change_percentage", LIST, advanced=True),
                *_flags("sparkline"),
            ),
        ),
        ServiceOperation(
            "coin",
            (
                _SEARCH_BY,
                _COIN_BY_ID,
                _PLATFORM,
                _CONTRACT,
                *_flags("market_data", "tickers", "community_data", "developer_data", "localization", "sparkline"),
            ),
        ),
        ServiceOperation("coins", _up_to()),
        ServiceOperation("history", (_COIN, ServiceField("date", DATE, required=True), *_flags("localization"))),
        ServiceOperation(
            "tickers",
            (
                _COIN,
                *_up_to(),
                ServiceField("exchange_ids", LIST, lookup="exchanges", advanced=True),
                ServiceField(
                    "order", CHOICE, advanced=True, choices=("trust_score_desc", "trust_score_asc", "volume_desc")
                ),
                *_flags("include_exchange_logo"),
            ),
        ),
    ),
)

# ---------- QuickChart ----------

_LISTS, _COLUMNS = {"mode": ("lists",)}, {"mode": ("columns",)}
_POINTS = ("circle", "cross", "crossRot", "dash", "line", "rect", "rectRot", "rectRounded", "star", "triangle")

QUICKCHART = Service(
    operations=(
        ServiceOperation(
            "chart",
            (
                ServiceField("type", CHOICE, default="bar", choices=("bar", "line", "pie", "doughnut", "polarArea")),
                ServiceField("mode", CHOICE, default="lists", choices=("lists", "columns")),
                ServiceField("labels", LIST, required=True, shown=_LISTS),
                ServiceField("data", JSON, required=True, shown=_LISTS),
                ServiceField("label", shown=_LISTS),
                ServiceField("label_column", required=True, shown=_COLUMNS),
                ServiceField("value_columns", LIST, required=True, shown=_COLUMNS),
                ServiceField("background_color", advanced=True),
                ServiceField("border_color", advanced=True),
                ServiceField("fill", FLAG, advanced=True, shown={"type": ("line",)}),
                ServiceField("point_style", CHOICE, advanced=True, choices=_POINTS, shown={"type": ("line",)}),
                ServiceField("horizontal", FLAG, advanced=True, shown={"type": ("bar",)}),
                ServiceField("chart_background", advanced=True),
                ServiceField("width", NUMBER, default=500, low=1, high=3000, advanced=True),
                ServiceField("height", NUMBER, default=300, low=1, high=3000, advanced=True),
                ServiceField("device_pixel_ratio", NUMBER, default=2, low=1, high=2, advanced=True),
                ServiceField("format", CHOICE, default="png", choices=("png", "svg", "webp", "pdf"), advanced=True),
                ServiceField("filename", default="chart", advanced=True),
            ),
            rows_when=_COLUMNS,
        ),
    ),
)

SERVICES: Mapping[NodeType, Service] = {NodeType.COINGECKO: COINGECKO, NodeType.QUICKCHART: QUICKCHART}
_ALIASES: Mapping[NodeType, tuple[str, ...]] = {
    NodeType.COINGECKO: ("crypto", "bitcoin", "price", "coin"),
    NodeType.QUICKCHART: ("chart", "graph", "image"),
}

SERVICE_NODES = tuple(
    Definition(
        kind,
        "services",
        frozenset({"items", "count"}),
        service.check,
        aliases=_ALIASES.get(kind, ()),
        collection_fields=("items",),
        effect=service.effect,
        can_fail=True,
        summary=("operation",),
        service=service,
    )
    for kind, service in SERVICES.items()
)
