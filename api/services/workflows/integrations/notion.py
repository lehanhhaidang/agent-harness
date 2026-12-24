"""Notion's API, version 2026-03-11: https://developers.notion.com/reference (spec W11-02)."""

import re
import unicodedata
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from services.workflows.integrations.base import Api, Call, Choice, Integration, Row, at
from services.workflows.run_contracts import NodeFailedError

PAGE_SIZE = 100
MAX_BLOCKS = 100
"""What one request may carry."""
_ID = re.compile(r"[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}(?![0-9a-f])", re.IGNORECASE)
NO_VALUE = frozenset({"is_empty", "is_not_empty"})
RELATIVE = frozenset({"this_week", "past_week", "past_month", "past_year", "next_week", "next_month", "next_year"})
TIMESTAMPS = frozenset({"created_time", "last_edited_time"})
_FILTER_TYPES = {
    "title": "rich_text",
    "url": "rich_text",
    "email": "rich_text",
    "created_by": "people",
    "last_edited_by": "people",
}
"""Property types whose filter has another name."""


def _refuse(message: str) -> NodeFailedError:
    return NodeFailedError("invalid_value", message)


def _id(text: str) -> str:
    """The id in an id or a link. A link to a block names it after `#`, one to an open row in `p`."""
    parts = urlsplit(text.strip())
    places = (parts.fragment, *parse_qs(parts.query).get("p", []), parts.path)
    found = next((ids[-1] for place in places if (ids := _ID.findall(place))), None)
    if found is None:
        raise _refuse(f"{text[:100]} is not a Notion id or link.")
    return found


# ---------- reading ----------


def _plain(texts: Any) -> str:
    return "".join(str(part.get("plain_text", "")) for part in texts or [])


def _name(value: Any) -> Any:
    return value.get("name") if value else None


def _rollup(value: Mapping[str, Any]) -> Any:
    kind = value.get("type")
    if kind != "array":
        return value.get(str(kind))
    return [_value(item) for item in value["array"]]


_READERS: Mapping[str, Callable[[Any], Any]] = {
    "title": _plain,
    "rich_text": _plain,
    "select": _name,
    "status": _name,
    "created_by": _name,
    "last_edited_by": _name,
    "multi_select": lambda options: [option["name"] for option in options],
    "people": lambda people: [(p.get("person") or {}).get("email") or p.get("name") or p.get("id") for p in people],
    "relation": lambda pages: [page["id"] for page in pages],
    "files": lambda files: [url for url in map(_address, files) if url],
    "formula": lambda formula: formula.get(formula.get("type")),
    "rollup": _rollup,
    "unique_id": lambda number: "-".join(str(p) for p in (number.get("prefix"), number.get("number")) if p is not None),
}


def _value(prop: Mapping[str, Any]) -> Any:
    kind = str(prop.get("type"))
    return _READERS.get(kind, lambda value: value)(prop.get(kind))


def _address(file: Mapping[str, Any]) -> str | None:
    return (file.get(str(file.get("type"))) or {}).get("url")


def _key(name: str) -> str:
    """A property's name as variables can name it: "Ngày đến" is `ngay_den`."""
    letters = unicodedata.normalize("NFKD", name.replace("đ", "d").replace("Đ", "D"))
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", letters.encode("ascii", "ignore").decode())
    return re.sub(r"[^a-z0-9]+", "_", spaced.lower()).strip("_") or "field"


def _simplified(found: Row) -> Row:
    """What people read of a page, a data source, or a database."""
    properties = found.get("properties") or {}
    if found.get("object") != "page":
        return {"id": found["id"], "name": found.get("name") or _plain(found.get("title")), "url": found.get("url")}
    name = next((_value(p) for p in properties.values() if p.get("type") == "title"), "")
    row = {"id": found["id"], "name": name, "url": found.get("url")}
    if (found.get("parent") or {}).get("type") in {"page_id", "workspace"}:
        return row
    for title, prop in properties.items():
        key = base = f"property_{_key(title)}"
        number = 2
        while key in row:
            key, number = f"{base}_{number}", number + 1
        row[key] = _value(prop)
    return row


def _shown(call: Call, found: Row) -> Row:
    row = _simplified(found) if call.values.get("simple") else dict(found)
    if call.values.get("download_files"):
        row["files"] = list(_files(call, found))
    return row


def _files(call: Call, page: Row) -> Iterator[Row]:
    for prop in (page.get("properties") or {}).values():
        for file in prop.get("files") or [] if prop.get("type") == "files" else []:
            if url := _address(file):
                name = file.get("name") or unquote(urlsplit(url).path.rpartition("/")[2])
                yield call.save(re.sub(r"[/\\:\0\r\n]", "_", name)[-200:] or "file", call.api.download(url))


def _pages(call: Call, method: str, path: str, query: Row | None = None) -> Iterator[Row]:
    asked = {**(query or {}), "page_size": min(call.page_size or PAGE_SIZE, PAGE_SIZE)}
    while True:
        found = call.api.get(path, asked) if method == "GET" else call.api.call(method, path, body=asked)
        yield from found["results"]
        if not found.get("has_more") or not found.get("next_cursor"):
            return
        asked["start_cursor"] = found["next_cursor"]


# ---------- writing ----------


def _text(value: str) -> list[Row]:
    return [{"text": {"content": value}}]


def _parts(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def _number(value: str) -> int | float | None:
    if not value.strip():
        return None
    try:
        number = float(value)
    except ValueError as error:
        raise _refuse(f"{value[:50]} is not a number.") from error
    return int(number) if number.is_integer() else number


def _checked(value: str) -> bool:
    return value.strip().lower() in {"true", "yes", "1", "x"}


def _dates(value: str) -> Row | None:
    start, _, end = (part.strip() for part in value.partition("/"))
    return {"start": start, "end": end or None} if start else None


def _external(url: str) -> Row:
    name = unquote(urlsplit(url).path.rpartition("/")[2]) or url
    return {"name": name[:100], "type": "external", "external": {"url": url}}


_WRITERS: Mapping[str, Callable[[str], Any]] = {
    "title": _text,
    "rich_text": lambda value: _text(value) if value else [],
    "number": _number,
    "select": lambda value: {"name": value} if value else None,
    "status": lambda value: {"name": value} if value else None,
    "multi_select": lambda value: [{"name": name} for name in _parts(value)],
    "checkbox": _checked,
    "date": _dates,
    "people": lambda value: [{"id": person} for person in _parts(value)],
    "relation": lambda value: [{"id": _id(page)} for page in _parts(value)],
    "files": lambda value: [_external(url) for url in _parts(value)],
    "url": lambda value: value or None,
    "email": lambda value: value or None,
    "phone_number": lambda value: value or None,
}


def _types(properties: Mapping[str, Any]) -> dict[str, str]:
    return {name: str(prop.get("type")) for name, prop in properties.items()}


def _typed(types: Mapping[str, str], name: str) -> str:
    if name not in types:
        raise _refuse(f"There is no property {name}. There are: {', '.join(types)}.")
    return types[name]


def _written(types: Mapping[str, str], rows: Iterable[Row]) -> Row:
    properties = {}
    for row in rows:
        kind = _typed(types, row["property"])
        if kind not in _WRITERS:
            raise _refuse(f"Notion fills in {row['property']} by itself.")
        properties[row["property"]] = {kind: _WRITERS[kind](row.get("value", ""))}
    return properties


def _block(block: Row) -> Row:
    kind = block["type"]
    if kind == "image":
        inside: Row = {"type": "external", "external": {"url": block["url"]}}
    else:
        inside = {"rich_text": _text(block.get("text", ""))}
        if kind == "to_do":
            inside["checked"] = block.get("checked", False)
    return {"object": "block", "type": kind, kind: inside}


def _content(call: Call) -> Row:
    values = call.values
    if values["content_type"] == "markdown":
        return {"markdown": values["markdown"]} if values.get("markdown") else {}
    if values["content_type"] == "json":
        blocks = values.get("blocks_json") or []
        if not isinstance(blocks, list):
            raise _refuse("The blocks are not a list.")
    else:
        blocks = [_block(block) for block in values.get("blocks") or []]
    return {"children": blocks} if blocks else {}


def _icon(call: Call) -> Row:
    icon = call.values.get("icon")
    if not icon:
        return {}
    if icon.startswith(("http://", "https://")):
        return {"icon": {"type": "external", "external": {"url": icon}}}
    return {"icon": {"type": "emoji", "emoji": icon}}


def _row_create(call: Call) -> Iterable[Row]:
    source = _id(call.values["data_source_id"])
    types = _types(call.api.get(at("data_sources", source))["properties"])
    title = next(name for name, kind in types.items() if kind == "title")
    properties = {title: {"title": _text(call.values["title"])}, **_written(types, call.values.get("properties") or [])}
    parent = {"type": "data_source_id", "data_source_id": source}
    body = {"parent": parent, "properties": properties, **_content(call), **_icon(call)}
    return [_shown(call, call.api.call("POST", "/pages", body=body))]


def _row_update(call: Call) -> Iterable[Row]:
    path, rows = at("pages", _id(call.values["page_id"])), call.values.get("properties") or []
    types = _types(call.api.get(path)["properties"]) if rows else {}
    body = {"properties": _written(types, rows), **_icon(call)}
    return [_shown(call, call.api.call("PATCH", path, body=body))]


def _row_get(call: Call) -> Iterable[Row]:
    return [_shown(call, call.api.get(at("pages", _id(call.values["page_id"]))))]


def _page_create(call: Call) -> Iterable[Row]:
    parent = {"page_id": _id(call.values["page_id"])}
    title = {"title": {"title": _text(call.values["title"])}}
    body = {"parent": parent, "properties": title, **_content(call), **_icon(call)}
    return [_shown(call, call.api.call("POST", "/pages", body=body))]


def _page_archive(call: Call) -> Iterable[Row]:
    path = at("pages", _id(call.values["page_id"]))
    return [_shown(call, call.api.call("PATCH", path, body={"in_trash": True}))]


# ---------- finding ----------


def _compared(kind: str, condition: str, value: str) -> Any:
    if condition in NO_VALUE:
        return True
    if condition in RELATIVE:
        return {}
    if kind in {"number", "unique_id"}:
        return _number(value)
    return _checked(value) if kind == "checkbox" else value


def _condition(types: Mapping[str, str], row: Row) -> Row:
    name, condition, value = row["property"], row["condition"], row.get("value", "")
    kind = _typed(types, name)
    if kind in TIMESTAMPS:
        return {"timestamp": kind, kind: {condition: _compared("date", condition, value)}}
    if kind == "formula":
        inside = _formula_type(condition, value)
        return {"property": name, "formula": {inside: {condition: _compared(inside, condition, value)}}}
    if kind == "rollup":
        raise _refuse(f"{name} is a rollup: write its filter as JSON.")
    compared = _FILTER_TYPES.get(kind, kind)
    return {"property": name, compared: {condition: _compared(compared, condition, value)}}


def _formula_type(condition: str, value: str) -> str:
    """What a formula gives is not in the schema, so the comparison tells."""
    if condition in RELATIVE or condition in {"before", "after", "on_or_before", "on_or_after"}:
        return "date"
    if value.strip().lower() in {"true", "false"}:
        return "checkbox"
    try:
        float(value)
    except ValueError:
        return "string"
    return "string" if condition in {"contains", "does_not_contain", "starts_with", "ends_with"} else "number"


def _filter(call: Call, types: Mapping[str, str]) -> Row:
    values = call.values
    if values["filter_by"] == "json":
        return {"filter": values["filter_json"]}
    conditions = [_condition(types, row) for row in values.get("conditions") or []]
    return {"filter": {"and" if values["match"] == "all" else "or": conditions}} if conditions else {}


def _sort(types: Mapping[str, str], row: Row) -> Row:
    kind = _typed(types, row["property"])
    by = {"timestamp": kind} if kind in TIMESTAMPS else {"property": row["property"]}
    return {**by, "direction": row["direction"]}


def _rows(call: Call) -> Iterable[Row]:
    values, path = call.values, at("data_sources", _id(call.values["data_source_id"]))
    named = values.get("conditions") or values.get("sorts")
    types = _types(call.api.get(path)["properties"]) if named else {}
    query = _filter(call, types)
    if sorts := values.get("sorts"):
        query["sorts"] = [_sort(types, row) for row in sorts]
    return (_shown(call, page) for page in call.first(_pages(call, "POST", f"{path}/query", query)))


def _search(call: Call, kind: str) -> Iterable[Row]:
    body: Row = {"filter": {"property": "object", "value": kind}, **call.given("query")}
    if edited := call.values.get("edited"):
        body["sort"] = {"timestamp": "last_edited_time", "direction": edited}
    return (_shown(call, found) for found in call.first(_pages(call, "POST", "/search", body)))


def _page_search(call: Call) -> Iterable[Row]:
    return _search(call, "page")


def _data_sources(call: Call) -> Iterable[Row]:
    return _search(call, "data_source")


def _data_source(call: Call) -> Iterable[Row]:
    return [_shown(call, call.api.get(at("data_sources", _id(call.values["data_source_id"]))))]


def _database(call: Call) -> Iterable[Row]:
    return [_shown(call, call.api.get(at("databases", _id(call.values["database_id"]))))]


# ---------- content ----------


def _markdown(call: Call) -> Iterable[Row]:
    page = call.values.get("page_id") or call.values["block_id"]
    query = {"include_transcript": True} if call.values.get("transcript") else None
    return [call.api.get(at("pages", _id(page), "markdown"), query)]


def _markdown_update(call: Call) -> Iterable[Row]:
    if call.values["update"] == "replace":
        body: Row = {"type": "replace_content", "replace_content": {"new_str": call.values.get("markdown", "")}}
    else:
        updates = [
            {
                "old_str": row["old"],
                "new_str": row.get("new", ""),
                **({"replace_all_matches": True} if row.get("every") else {}),
            }
            for row in call.values["updates"]
        ]
        body = {"type": "update_content", "update_content": {"content_updates": updates}}
    path = at("pages", _id(call.values["page_id"]), "markdown")
    return [call.api.call("PATCH", path, body=body)]


def _append(call: Call) -> Iterable[Row]:
    path = at("blocks", _id(call.values["block_id"]), "children")
    blocks = [_block(block) for block in call.values["blocks"]]
    for start in range(0, len(blocks), MAX_BLOCKS):
        yield call.api.call("PATCH", path, body={"children": blocks[start : start + MAX_BLOCKS]})


def _children(call: Call) -> Iterable[Row]:
    return call.first(_inside(call, _id(call.values["block_id"])))


def _inside(call: Call, parent: str) -> Iterator[Row]:
    for block in _pages(call, "GET", at("blocks", parent, "children")):
        yield _readable(block, parent) if call.values.get("simple") else {**block, "parent_id": parent}
        deeper = block.get("has_children") and block.get("type") not in {"child_page", "unsupported"}
        if deeper and call.values.get("nested"):
            yield from _inside(call, block["id"])


def _readable(block: Row, parent: str) -> Row:
    kind = str(block.get("type"))
    inside = block.get(kind) or {}
    content = inside.get("title") if kind in {"child_page", "child_database"} else _plain(inside.get("rich_text"))
    row = {"id": block["id"], "parent_id": parent, "type": kind, "content": content or _address(inside) or ""}
    return {**row, "checked": inside["checked"]} if "checked" in inside else row


def _users(call: Call) -> Iterable[Row]:
    return call.first(_pages(call, "GET", "/users"))


def _user(call: Call) -> Iterable[Row]:
    return [call.api.get(at("users", _id(call.values["user_id"])))]


# ---------- lookups ----------


def _find_data_sources(api: Api, text: str, _: Sequence[str]) -> Iterable[Choice]:
    body = {"query": text, "filter": {"property": "object", "value": "data_source"}, "page_size": PAGE_SIZE}
    found = api.call("POST", "/search", body=body)["results"]
    return [(row["id"], _simplified(row)["name"] or row["id"]) for row in found]


def _find_properties(api: Api, text: str, by: Sequence[str]) -> Iterable[Choice]:
    if not by or not by[0]:
        return []
    types = _types(api.get(at("data_sources", _id(by[0])))["properties"])
    return [(name, f"{name} ({kind})") for name, kind in types.items() if text.lower() in name.lower()]


def _find_users(api: Api, text: str, _: Sequence[str]) -> Iterable[Choice]:
    people = api.get("/users", {"page_size": PAGE_SIZE})["results"]
    return [(p["id"], p.get("name") or p["id"]) for p in people if text.lower() in (p.get("name") or "").lower()]


NOTION = Integration(
    "https://api.notion.com/v1",
    {
        "row_create": _row_create,
        "row_get": _row_get,
        "rows": _rows,
        "row_update": _row_update,
        "page_create": _page_create,
        "page_archive": _page_archive,
        "page_search": _page_search,
        "page_markdown": _markdown,
        "page_markdown_update": _markdown_update,
        "block_append": _append,
        "block_children": _children,
        "block_markdown": _markdown,
        "data_source": _data_source,
        "data_sources": _data_sources,
        "database": _database,
        "users": _users,
        "user": _user,
    },
    {"data_sources": _find_data_sources, "properties": _find_properties, "users": _find_users},
    headers={"Notion-Version": "2026-03-11"},
)
