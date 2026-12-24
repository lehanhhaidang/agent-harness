"""The services steps can use, with their operations and fields (spec W11-01)."""

from collections.abc import Mapping
from dataclasses import replace

from domain.workflows.definition import Definition
from domain.workflows.service_nodes import CredentialUse, FieldKind, Service, ServiceField, ServiceOperation
from enums.workflows import Effect, NodeType

LONG, NUMBER, FLAG, CHOICE, LIST, JSON, DATE, ROWS, FILES, FORM = (
    FieldKind.LONG,
    FieldKind.NUMBER,
    FieldKind.FLAG,
    FieldKind.CHOICE,
    FieldKind.LIST,
    FieldKind.JSON,
    FieldKind.DATE,
    FieldKind.ROWS,
    FieldKind.FILES,
    FieldKind.FORM,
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
_PROPERTY = ServiceField("property", required=True, lookup="properties", lookup_by=("data_source_id",))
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

# ---------- Google Sheets ----------

_SPREADSHEET = ServiceField("spreadsheet_id", required=True, lookup="spreadsheets")
_SHEET = ServiceField("sheet", required=True, lookup="sheets", lookup_by=("spreadsheet_id",))
_COLUMN = ServiceField("column", required=True, lookup="columns", lookup_by=("spreadsheet_id", "sheet"))
_HEADER_ROW = ServiceField("header_row", NUMBER, default=1, low=1, advanced=True)
_DATA_ROW = ServiceField("data_row", NUMBER, default=2, low=1, advanced=True)
_FROM_ROW = {"columns_from": ("row",)}
_WRITTEN = (
    ServiceField("columns_from", CHOICE, default="fields", choices=("fields", "row")),
    ServiceField(
        "columns",
        ROWS,
        required=True,
        columns=(_COLUMN, ServiceField("value", LONG)),
        shown={"columns_from": ("fields",)},
    ),
    ServiceField("extra", CHOICE, default="add", choices=("add", "ignore", "error"), advanced=True),
    ServiceField("cell_format", CHOICE, default="USER_ENTERED", choices=("USER_ENTERED", "RAW"), advanced=True),
    _HEADER_ROW,
)
_MATCH_COLUMN = replace(_COLUMN, name="match_column")
_START_COLUMN = ServiceField("start_column", required=True, default="A", shown={"what": ("columns",)})
_START_ROW = ServiceField("start_row", NUMBER, required=True, default=2, low=1, shown={"what": ("rows",)})
_COUNT = ServiceField("count", NUMBER, default=1, low=1, shown={"what": ("rows", "columns")})

GOOGLE_SHEETS = Service(
    credential=CredentialUse.REQUIRED,
    hosts=("sheets.googleapis.com", "www.googleapis.com"),
    operations=(
        ServiceOperation(
            "rows",
            (
                _SPREADSHEET,
                _SHEET,
                ServiceField("filters", ROWS, columns=(_COLUMN, ServiceField("value"))),
                ServiceField("match", CHOICE, default="all", choices=("all", "any"), advanced=True),
                ServiceField("first_only", FLAG, advanced=True),
                ServiceField("range", advanced=True),
                _HEADER_ROW,
                _DATA_ROW,
                ServiceField("read_until", CHOICE, default="last", choices=("last", "empty"), advanced=True),
                ServiceField(
                    "show",
                    CHOICE,
                    default="UNFORMATTED_VALUE",
                    choices=("UNFORMATTED_VALUE", "FORMATTED_VALUE", "FORMULA"),
                    advanced=True,
                ),
                ServiceField(
                    "show_dates",
                    CHOICE,
                    default="FORMATTED_STRING",
                    choices=("FORMATTED_STRING", "SERIAL_NUMBER"),
                    advanced=True,
                ),
            ),
        ),
        ServiceOperation("append", (_SPREADSHEET, _SHEET, *_WRITTEN), WRITE, rows_when=_FROM_ROW),
        ServiceOperation(
            "upsert", (_SPREADSHEET, _SHEET, _MATCH_COLUMN, *_WRITTEN, _DATA_ROW), WRITE, rows_when=_FROM_ROW
        ),
        ServiceOperation(
            "update", (_SPREADSHEET, _SHEET, _MATCH_COLUMN, *_WRITTEN, _DATA_ROW), WRITE, rows_when=_FROM_ROW
        ),
        ServiceOperation(
            "clear",
            (
                _SPREADSHEET,
                _SHEET,
                ServiceField("what", CHOICE, default="sheet", choices=("sheet", "rows", "columns", "range")),
                ServiceField("keep_header", FLAG, shown={"what": ("sheet",)}),
                _START_ROW,
                _START_COLUMN,
                _COUNT,
                ServiceField("range", required=True, shown={"what": ("range",)}),
            ),
            WRITE,
        ),
        ServiceOperation(
            "remove",
            (
                _SPREADSHEET,
                _SHEET,
                ServiceField("what", CHOICE, default="rows", choices=("rows", "columns")),
                _START_ROW,
                _START_COLUMN,
                _COUNT,
            ),
            WRITE,
        ),
        ServiceOperation(
            "sheet_create",
            (
                _SPREADSHEET,
                ServiceField("title", required=True),
                ServiceField("index", NUMBER, low=0, advanced=True),
                ServiceField("tab_color", advanced=True),
                ServiceField("hidden", FLAG, advanced=True),
            ),
            WRITE,
        ),
        ServiceOperation("sheet_delete", (_SPREADSHEET, _SHEET), WRITE),
        ServiceOperation(
            "spreadsheet_create",
            (ServiceField("title", required=True), ServiceField("sheets", LIST), ServiceField("locale", advanced=True)),
            WRITE,
        ),
        ServiceOperation("spreadsheet_delete", (_SPREADSHEET,), WRITE),
    ),
)

# ---------- Gmail ----------

_MESSAGE = ServiceField("message_id", required=True)
_THREAD = ServiceField("thread_id", required=True)
_DRAFT = ServiceField("draft_id", required=True)
_LABEL = ServiceField("label_id", required=True, lookup="labels")
_LABELS = ServiceField("label_ids", LIST, required=True, lookup="labels")
_SUBJECT = ServiceField("subject", required=True)
_MAIL_BODY = (
    ServiceField("body_type", CHOICE, default="html", choices=("html", "text")),
    ServiceField("body", LONG, required=True),
)
_COPIES = (
    ServiceField("files", FILES, advanced=True),
    ServiceField("cc", advanced=True),
    ServiceField("bcc", advanced=True),
)
_REPLIES_TO = ServiceField("replies_to", advanced=True)
_SENDER_NAME = ServiceField("sender_name", advanced=True)
_REPLY = (
    *_MAIL_BODY,
    ServiceField("answer_to", CHOICE, default="everyone", choices=("everyone", "sender", "recipients"), advanced=True),
    *_COPIES,
    _SENDER_NAME,
)
_MAIL_FILTERS = (
    *_up_to(50),
    ServiceField("query"),
    replace(_LABELS, required=False),
    ServiceField("sender"),
    ServiceField("read_status", CHOICE, default="both", choices=("both", "unread", "read")),
    ServiceField("after", DATE, advanced=True),
    ServiceField("before", DATE, advanced=True),
    ServiceField("spam_and_trash", FLAG, advanced=True),
)
_WHOLE_FILES = ServiceField("download_files", FLAG, shown={"simple": (False,)})

_ASKS_APPROVAL, _ASKS_ON_PAGE = {"answer_type": ("approval",)}, {"answer_type": ("text", "form")}
_STYLES = ("primary", "secondary")
_BOTH = {**_ASKS_APPROVAL, "approval": ("double",)}
_QUESTION = (
    ServiceField("answer_type", CHOICE, default="approval", choices=("approval", "text", "form")),
    ServiceField("approval", CHOICE, default="single", choices=("single", "double"), shown=_ASKS_APPROVAL),
    ServiceField("form", FORM, required=True, shown={"answer_type": ("form",)}),
    ServiceField("wait_hours", NUMBER, default=720, low=1, high=720),
    ServiceField("approve_label", default="Approve", shown=_ASKS_APPROVAL, advanced=True),
    ServiceField("approve_style", CHOICE, default="primary", choices=_STYLES, shown=_ASKS_APPROVAL, advanced=True),
    ServiceField("decline_label", default="Decline", shown=_BOTH, advanced=True),
    ServiceField("decline_style", CHOICE, default="secondary", choices=_STYLES, shown=_BOTH, advanced=True),
    ServiceField("button_label", default="Respond", shown=_ASKS_ON_PAGE, advanced=True),
    ServiceField("page_title", shown=_ASKS_ON_PAGE, advanced=True),
    ServiceField("page_text", LONG, shown=_ASKS_ON_PAGE, advanced=True),
    ServiceField("submit_label", shown=_ASKS_ON_PAGE, advanced=True),
    ServiceField("page_css", LONG, shown=_ASKS_ON_PAGE, advanced=True),
)

GMAIL = Service(
    credential=CredentialUse.REQUIRED,
    hosts=("gmail.googleapis.com",),
    operations=(
        ServiceOperation(
            "message_send",
            (ServiceField("to", required=True), _SUBJECT, *_MAIL_BODY, *_COPIES, _REPLIES_TO, _SENDER_NAME),
            WRITE,
        ),
        ServiceOperation(
            "message_ask",
            (
                ServiceField("to", required=True),
                _SUBJECT,
                ServiceField("body", LONG, required=True),
                *_QUESTION,
                _SENDER_NAME,
            ),
            WRITE,
            asks=True,
        ),
        ServiceOperation("message_reply", (_MESSAGE, *_REPLY), WRITE),
        ServiceOperation("message_get", (_MESSAGE, _SIMPLE, _WHOLE_FILES)),
        ServiceOperation("messages", (*_MAIL_FILTERS, _SIMPLE, _WHOLE_FILES)),
        ServiceOperation("message_read", (_MESSAGE,), WRITE),
        ServiceOperation("message_unread", (_MESSAGE,), WRITE),
        ServiceOperation("message_label_add", (_MESSAGE, _LABELS), WRITE),
        ServiceOperation("message_label_remove", (_MESSAGE, _LABELS), WRITE),
        ServiceOperation("message_delete", (_MESSAGE,), WRITE),
        ServiceOperation(
            "thread_get", (_THREAD, _SIMPLE, _WHOLE_FILES, ServiceField("only_messages", FLAG, advanced=True))
        ),
        ServiceOperation("threads", _MAIL_FILTERS),
        ServiceOperation(
            "thread_reply",
            (_THREAD, replace(_MESSAGE, lookup="thread_messages", lookup_by=("thread_id",)), *_REPLY),
            WRITE,
        ),
        ServiceOperation("thread_label_add", (_THREAD, _LABELS), WRITE),
        ServiceOperation("thread_label_remove", (_THREAD, _LABELS), WRITE),
        ServiceOperation("thread_trash", (_THREAD,), WRITE),
        ServiceOperation("thread_untrash", (_THREAD,), WRITE),
        ServiceOperation("thread_delete", (_THREAD,), WRITE),
        ServiceOperation(
            "draft_create",
            (
                _SUBJECT,
                *_MAIL_BODY,
                ServiceField("to", advanced=True),
                *_COPIES,
                _REPLIES_TO,
                ServiceField("from_alias", lookup="aliases", advanced=True),
                replace(_THREAD, required=False, advanced=True),
            ),
            WRITE,
        ),
        ServiceOperation("draft_get", (_DRAFT, *_flags("download_files"))),
        ServiceOperation("drafts", (*_up_to(50), *_flags("spam_and_trash", "download_files"))),
        ServiceOperation("draft_delete", (_DRAFT,), WRITE),
        ServiceOperation(
            "label_create",
            (
                ServiceField("name", required=True),
                ServiceField(
                    "in_label_list",
                    CHOICE,
                    default="labelShow",
                    choices=("labelShow", "labelShowIfUnread", "labelHide"),
                    advanced=True,
                ),
                ServiceField("in_message_list", CHOICE, default="show", choices=("show", "hide"), advanced=True),
            ),
            WRITE,
        ),
        ServiceOperation("label_get", (_LABEL,)),
        ServiceOperation("labels", _up_to(50)),
        ServiceOperation("label_delete", (_LABEL,), WRITE),
    ),
)

SERVICES: Mapping[NodeType, Service] = {
    NodeType.COINGECKO: COINGECKO,
    NodeType.QUICKCHART: QUICKCHART,
    NodeType.NOTION: NOTION,
    NodeType.X: X,
    NodeType.GOOGLE_SHEETS: GOOGLE_SHEETS,
    NodeType.GMAIL: GMAIL,
}
_ALIASES: Mapping[NodeType, tuple[str, ...]] = {
    NodeType.COINGECKO: ("crypto", "bitcoin", "price", "coin"),
    NodeType.QUICKCHART: ("chart", "graph", "image"),
    NodeType.NOTION: ("database", "page", "note", "wiki"),
    NodeType.X: ("twitter", "tweet", "post", "social"),
    NodeType.GOOGLE_SHEETS: ("spreadsheet", "excel", "table"),
    NodeType.GMAIL: ("email", "mail", "google"),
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
