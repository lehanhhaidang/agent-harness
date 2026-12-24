"""Notion's operations (spec W11-02). Answers follow the API reference for version 2026-03-11."""

from typing import Any

import pytest

from enums.workflows import NodeType
from services.workflows.run_contracts import NodeFailedError
from services.workflows.service_steps import lookup_options
from tests.unit.services.workflows.test_service_steps import Page, Web, run

ID = "0123456789abcdef0123456789abcdef"
SCHEMA = {
    "Tên": {"type": "title"},
    "Notes": {"type": "rich_text"},
    "Price": {"type": "number"},
    "Tags": {"type": "multi_select"},
    "State": {"type": "status"},
    "Due": {"type": "date"},
    "Done": {"type": "checkbox"},
    "Who": {"type": "people"},
    "Docs": {"type": "files"},
    "Created": {"type": "created_time"},
    "Total": {"type": "formula"},
}


def text(value: str) -> list[dict[str, Any]]:
    return [{"type": "text", "plain_text": value}]


ROW = {
    "object": "page",
    "id": ID,
    "url": "https://notion.so/x",
    "parent": {"type": "data_source_id"},
    "properties": {
        "Tên": {"type": "title", "title": text("Gold")},
        "Price": {"type": "number", "number": 5},
        "Tags": {"type": "multi_select", "multi_select": [{"name": "a"}, {"name": "b"}]},
        "State": {"type": "status", "status": {"name": "Open"}},
        "Docs": {
            "type": "files",
            "files": [{"name": "a.pdf", "type": "file", "file": {"url": "https://s3.test/a.pdf"}}],
        },
        "Total": {"type": "formula", "formula": {"type": "number", "number": 7}},
    },
}


def notion(answers: dict[str, Any], **settings: Any) -> tuple[Web, list[dict[str, Any]]]:
    web = Web(answers)
    return web, run(NodeType.NOTION, web, **settings)


def row(name: str, value: Any) -> dict[str, Any]:
    return {"property": name, "value": value}


def test_a_new_row_gets_each_property_in_its_own_type() -> None:
    properties = [
        row("Notes", "hi"),
        row("Price", "5.5"),
        row("Tags", "a, b"),
        row("State", "Open"),
        row("Due", "2026-12-24/2026-12-25"),
        row("Done", "true"),
        row("Who", f"{ID}"),
        row("Docs", "https://a.test/x.pdf"),
    ]
    web, rows = notion(
        {f"/data_sources/{ID}": {"properties": SCHEMA}, "/pages": ROW},
        operation="row_create",
        data_source_id=ID,
        title="Gold",
        properties=properties,
        content_type="markdown",
        markdown="# Hello",
        icon="🔥",
    )
    body = web.sent[-1][3]
    assert body["parent"] == {"type": "data_source_id", "data_source_id": ID}
    assert body["markdown"] == "# Hello"
    assert body["icon"] == {"type": "emoji", "emoji": "🔥"}
    assert body["properties"] == {
        "Tên": {"title": [{"text": {"content": "Gold"}}]},
        "Notes": {"rich_text": [{"text": {"content": "hi"}}]},
        "Price": {"number": 5.5},
        "Tags": {"multi_select": [{"name": "a"}, {"name": "b"}]},
        "State": {"status": {"name": "Open"}},
        "Due": {"date": {"start": "2026-12-24", "end": "2026-12-25"}},
        "Done": {"checkbox": True},
        "Who": {"people": [{"id": ID}]},
        "Docs": {"files": [{"name": "x.pdf", "type": "external", "external": {"url": "https://a.test/x.pdf"}}]},
    }
    assert rows[0] == {
        "id": ID,
        "name": "Gold",
        "url": "https://notion.so/x",
        "property_ten": "Gold",
        "property_price": 5,
        "property_tags": ["a", "b"],
        "property_state": "Open",
        "property_docs": ["https://s3.test/a.pdf"],
        "property_total": 7,
    }


def test_an_update_reads_types_from_the_page_and_an_empty_value_clears() -> None:
    link = f"https://www.notion.so/team/Gold-{ID}?pvs=4"
    web, _ = notion(
        {f"/pages/{ID}": ROW}, operation="row_update", page_id=link, properties=[row("Price", ""), row("State", "Done")]
    )
    assert [sent[0] for sent in web.sent] == ["GET", "PATCH"]
    assert web.sent[-1][3] == {"properties": {"Price": {"number": None}, "State": {"status": {"name": "Done"}}}}
    with pytest.raises(NodeFailedError, match="invalid_value"):
        notion({f"/pages/{ID}": ROW}, operation="row_update", page_id=link, properties=[row("Nope", "1")])


def test_rows_with_conditions_sorts_and_pages() -> None:
    answers = [
        Page({"results": [ROW], "has_more": True, "next_cursor": "c2"}),
        Page({"results": [ROW, ROW], "has_more": False}),
    ]
    web, rows = notion(
        {f"/data_sources/{ID}": {"properties": SCHEMA}, "/query": answers},
        operation="rows",
        data_source_id=ID,
        limit=3,
        filter_by="conditions",
        match="all",
        conditions=[
            {"property": "Price", "condition": "greater_than", "value": "3"},
            {"property": "Tên", "condition": "contains", "value": "Go"},
            {"property": "Due", "condition": "past_week"},
            {"property": "Created", "condition": "after", "value": "2026-01-01"},
            {"property": "Tags", "condition": "is_empty"},
        ],
        sorts=[{"property": "Price", "direction": "descending"}, {"property": "Created", "direction": "ascending"}],
    )
    first, second = web.sent[-2][3], web.sent[-1][3]
    assert first["filter"] == {
        "and": [
            {"property": "Price", "number": {"greater_than": 3}},
            {"property": "Tên", "rich_text": {"contains": "Go"}},
            {"property": "Due", "date": {"past_week": {}}},
            {"timestamp": "created_time", "created_time": {"after": "2026-01-01"}},
            {"property": "Tags", "multi_select": {"is_empty": True}},
        ]
    }
    assert first["sorts"] == [
        {"property": "Price", "direction": "descending"},
        {"timestamp": "created_time", "direction": "ascending"},
    ]
    assert (first["page_size"], second["start_cursor"], len(rows)) == (3, "c2", 3)


def test_files_of_a_row_are_saved() -> None:
    web, rows = notion({f"/pages/{ID}": ROW, "/a.pdf": b"PDF"}, operation="row_get", page_id=ID, download_files=True)
    assert rows[0]["files"] == [{"file_id": "f1", "name": "a.pdf", "size": 3}]
    assert web.sent[-1][1] == "/a.pdf"


def test_blocks() -> None:
    blocks = [
        {"type": "heading_1", "text": "Report"},
        {"type": "to_do", "text": "Check", "checked": True},
        {"type": "image", "url": "https://a.test/x.png"},
    ]
    web, _ = notion({"/children": {"results": []}}, operation="block_append", block_id=ID, blocks=blocks)
    assert web.sent[0][3]["children"] == [
        {"object": "block", "type": "heading_1", "heading_1": {"rich_text": [{"text": {"content": "Report"}}]}},
        {
            "object": "block",
            "type": "to_do",
            "to_do": {"rich_text": [{"text": {"content": "Check"}}], "checked": True},
        },
        {
            "object": "block",
            "type": "image",
            "image": {"type": "external", "external": {"url": "https://a.test/x.png"}},
        },
    ]


def test_child_blocks_can_go_deeper() -> None:
    parent = {"id": "p1", "type": "toggle", "has_children": True, "toggle": {"rich_text": text("Open me")}}
    child = {"id": "c1", "type": "paragraph", "has_children": False, "paragraph": {"rich_text": text("Inside")}}
    answers = {f"/blocks/{ID}/children": {"results": [parent]}, "/blocks/p1/children": {"results": [child]}}
    _, rows = notion(answers, operation="block_children", block_id=ID, nested=True)
    assert [(r["id"], r["parent_id"], r["content"]) for r in rows] == [("p1", ID, "Open me"), ("c1", "p1", "Inside")]


def test_markdown_of_a_page() -> None:
    web, rows = notion({"/markdown": {"markdown": "# Hi"}}, operation="page_markdown", page_id=ID)
    assert (web.sent[0][1], rows) == (f"/v1/pages/{ID}/markdown", [{"markdown": "# Hi"}])
    updates = [{"old": "a", "new": "b", "every": True}]
    web, _ = notion({"/markdown": {}}, operation="page_markdown_update", page_id=ID, update="parts", updates=updates)
    assert web.sent[0][3] == {
        "type": "update_content",
        "update_content": {"content_updates": [{"old_str": "a", "new_str": "b", "replace_all_matches": True}]},
    }


def test_the_rest() -> None:
    web, _ = notion({f"/pages/{ID}": ROW}, operation="page_archive", page_id=ID)
    assert web.sent[0][3] == {"in_trash": True}
    found = {"object": "data_source", "id": "d", "title": text("Tasks"), "url": "u"}
    web, rows = notion({"/search": {"results": [found]}}, operation="data_sources", query="ta")
    assert web.sent[0][3]["filter"] == {"property": "object", "value": "data_source"}
    assert rows == [{"id": "d", "name": "Tasks", "url": "u"}]
    _, rows = notion({"/users": {"results": [{"id": "u1"}], "has_more": False}}, operation="users")
    assert rows == [{"id": "u1"}]


def test_a_database_link_and_its_properties_as_choices() -> None:
    web: Any = Web({f"/data_sources/{ID}": {"properties": SCHEMA}})
    found = lookup_options(NodeType.NOTION, "properties", web, None, "pr", [ID])
    assert found == [("Price", "Price (number)")]
    with pytest.raises(NodeFailedError, match="invalid_value"):
        notion({}, operation="row_get", page_id="not a page")
