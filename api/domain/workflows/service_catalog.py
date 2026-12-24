"""The services steps can use, with their operations and fields (spec W11-01)."""

from collections.abc import Mapping
from dataclasses import replace

from domain.workflows.definition import Definition
from domain.workflows.service_nodes import CredentialUse, FieldKind, Service, ServiceField, ServiceOperation
from enums.workflows import Effect, NodeType

LONG, NUMBER, FLAG, CHOICE, LIST, JSON, DATE, ROWS = (
    FieldKind.LONG,
    FieldKind.NUMBER,
    FieldKind.FLAG,
    FieldKind.CHOICE,
    FieldKind.LIST,
    FieldKind.JSON,
    FieldKind.DATE,
    FieldKind.ROWS,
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

# ---------- Notion ----------

_SIMPLE = ServiceField("simple", FLAG, default=True)
_PAGE = ServiceField("page_id", required=True)
_BLOCK = ServiceField("block_id", required=True)
_DATA_SOURCE = ServiceField("data_source_id", required=True, lookup="data_sources")
_PROPERTY = ServiceField("property", required=True, lookup="properties", lookup_by="data_source_id")
_PROPERTIES = ServiceField("properties", ROWS, columns=(_PROPERTY, ServiceField("value", LONG)))
_ICON = ServiceField("icon", advanced=True)
_TRANSCRIPT = ServiceField("transcript", FLAG, advanced=True)
_BLOCK_TYPES = (
    "paragraph",
    "heading_1",
    "heading_2",
    "heading_3",
    "toggle",
    "to_do",
    "bulleted_list_item",
    "numbered_list_item",
    "image",
)
_BLOCK_COLUMNS = (
    ServiceField("type", CHOICE, default="paragraph", choices=_BLOCK_TYPES),
    ServiceField("text", LONG, shown={"type": _BLOCK_TYPES[:-1]}),
    ServiceField("checked", FLAG, shown={"type": ("to_do",)}),
    ServiceField("url", required=True, shown={"type": ("image",)}),
)
_BLOCKS = ServiceField("blocks", ROWS, columns=_BLOCK_COLUMNS, shown={"content_type": ("blocks",)})
_CONTENT = (
    ServiceField("content_type", CHOICE, default="blocks", choices=("blocks", "markdown", "json")),
    _BLOCKS,
    ServiceField("markdown", LONG, shown={"content_type": ("markdown",)}),
    ServiceField("blocks_json", JSON, shown={"content_type": ("json",)}),
)
_BY_CONDITIONS = {"filter_by": ("conditions",)}
_CONDITIONS = (
    "equals",
    "does_not_equal",
    "contains",
    "does_not_contain",
    "starts_with",
    "ends_with",
    "greater_than",
    "less_than",
    "greater_than_or_equal_to",
    "less_than_or_equal_to",
    "before",
    "after",
    "on_or_before",
    "on_or_after",
    "is_empty",
    "is_not_empty",
    "this_week",
    "past_week",
    "past_month",
    "past_year",
    "next_week",
    "next_month",
    "next_year",
)
_DIRECTIONS = ("ascending", "descending")
_SEARCH = (
    ServiceField("query"),
    *_up_to(),
    _SIMPLE,
    ServiceField("edited", CHOICE, choices=_DIRECTIONS, advanced=True),
)
WRITE = Effect.WRITE

NOTION = Service(
    credential=CredentialUse.REQUIRED,
    hosts=("api.notion.com",),
    operations=(
        ServiceOperation(
            "row_create",
            (_DATA_SOURCE, ServiceField("title", required=True), _PROPERTIES, *_CONTENT, _SIMPLE, _ICON),
            WRITE,
        ),
        ServiceOperation("row_get", (_PAGE, _SIMPLE, *_flags("download_files"))),
        ServiceOperation(
            "rows",
            (
                _DATA_SOURCE,
                ServiceField("filter_by", CHOICE, default="none", choices=("none", "conditions", "json")),
                ServiceField("match", CHOICE, default="any", choices=("any", "all"), shown=_BY_CONDITIONS),
                ServiceField(
                    "conditions",
                    ROWS,
                    columns=(
                        _PROPERTY,
                        ServiceField("condition", CHOICE, required=True, choices=_CONDITIONS),
                        ServiceField("value"),
                    ),
                    shown=_BY_CONDITIONS,
                ),
                ServiceField("filter_json", JSON, required=True, shown={"filter_by": ("json",)}),
                *_up_to(),
                _SIMPLE,
                ServiceField(
                    "sorts",
                    ROWS,
                    columns=(_PROPERTY, ServiceField("direction", CHOICE, default="ascending", choices=_DIRECTIONS)),
                    advanced=True,
                ),
                *_flags("download_files"),
            ),
        ),
        ServiceOperation("row_update", (_PAGE, _PROPERTIES, _SIMPLE, _ICON), WRITE),
        ServiceOperation(
            "page_create",
            (_PAGE, ServiceField("title", required=True), *_CONTENT, _SIMPLE, _ICON),
            WRITE,
        ),
        ServiceOperation("page_archive", (_PAGE, _SIMPLE), WRITE),
        ServiceOperation("page_search", _SEARCH),
        ServiceOperation("page_markdown", (_PAGE, _TRANSCRIPT)),
        ServiceOperation(
            "page_markdown_update",
            (
                _PAGE,
                ServiceField("update", CHOICE, default="replace", choices=("replace", "parts")),
                ServiceField("markdown", LONG, shown={"update": ("replace",)}),
                ServiceField(
                    "updates",
                    ROWS,
                    required=True,
                    columns=(
                        ServiceField("old", LONG, required=True),
                        ServiceField("new", LONG),
                        ServiceField("every", FLAG),
                    ),
                    shown={"update": ("parts",)},
                ),
            ),
            WRITE,
        ),
        ServiceOperation("block_append", (_BLOCK, replace(_BLOCKS, required=True, shown={})), WRITE),
        ServiceOperation("block_children", (_BLOCK, *_up_to(), _SIMPLE, ServiceField("nested", FLAG))),
        ServiceOperation("block_markdown", (_BLOCK, _TRANSCRIPT)),
        ServiceOperation("data_source", (_DATA_SOURCE, _SIMPLE)),
        ServiceOperation("data_sources", _SEARCH),
        ServiceOperation("database", (ServiceField("database_id", required=True), _SIMPLE)),
        ServiceOperation("users", _up_to()),
        ServiceOperation("user", (ServiceField("user_id", required=True, lookup="users"),)),
    ),
)

# ---------- X ----------

_POST = ServiceField("post_id", required=True)
_USER = ServiceField("user", required=True)
_TEXT = ServiceField("text", LONG, required=True)
_MEDIA = ServiceField("media_ids", LIST, advanced=True)

X = Service(
    credential=CredentialUse.REQUIRED,
    hosts=("api.x.com",),
    operations=(
        ServiceOperation(
            "search",
            (
                ServiceField("query", required=True),
                *_up_to(10),
                ServiceField("sort", CHOICE, choices=("recency", "relevancy"), advanced=True),
                ServiceField("after", DATE, advanced=True),
                ServiceField("before", DATE, advanced=True),
                ServiceField("tweet_fields", LIST, advanced=True),
            ),
        ),
        ServiceOperation(
            "post",
            (
                _TEXT,
                ServiceField("reply_to", advanced=True),
                ServiceField("quote", advanced=True),
                _MEDIA,
                ServiceField("place_id", advanced=True),
            ),
            WRITE,
        ),
        ServiceOperation("delete", (_POST,), WRITE),
        ServiceOperation("like", (_POST,), WRITE),
        ServiceOperation("repost", (_POST,), WRITE),
        ServiceOperation("user", (ServiceField("me", FLAG, default=False), replace(_USER, shown={"me": (False,)}))),
        ServiceOperation("list_add", (ServiceField("list_id", required=True), _USER), WRITE),
        ServiceOperation("message", (_USER, _TEXT, _MEDIA), WRITE),
    ),
)

SERVICES: Mapping[NodeType, Service] = {
    NodeType.COINGECKO: COINGECKO,
    NodeType.QUICKCHART: QUICKCHART,
    NodeType.NOTION: NOTION,
    NodeType.X: X,
}
_ALIASES: Mapping[NodeType, tuple[str, ...]] = {
    NodeType.COINGECKO: ("crypto", "bitcoin", "price", "coin"),
    NodeType.QUICKCHART: ("chart", "graph", "image"),
    NodeType.NOTION: ("database", "page", "note", "wiki"),
    NodeType.X: ("twitter", "tweet", "post", "social"),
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
