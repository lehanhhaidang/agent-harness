"""Trying tools, where they are used, and exporting the audit log (spec P3-09)."""

import csv
import io

from fastapi.testclient import TestClient

from tests.integration.controllers.test_app_tools import hr_app, signed_in
from tests.integration.controllers.test_widget_chat import ready_app


def test_an_admin_tries_a_tool_and_it_is_audited(client: TestClient) -> None:
    ready_app(client)
    csrf = signed_in(client)

    def attempt(tool: str, **body: object) -> tuple[int, dict]:
        answer = client.post(f"/console/api/tools/{tool}/try", json=body, headers=csrf)
        return answer.status_code, answer.json()

    code, result = attempt("calculate", arguments={"expression": "6 * 7"})
    assert (code, result["error_code"], "42" in result["text"]) == (200, None, True)
    _, failed = attempt("calculate", arguments={"expression": "import os"})
    assert failed["error_code"] == "invalid_arguments"

    assert attempt("nope")[1]["code"] == "tool_not_found"
    assert attempt("search_knowledge", arguments={"query": "x"})[1]["code"] == "tool_needs_chat"
    assert attempt("http_request", arguments={})[1]["code"] == "invalid_tool_settings"
    events = client.get("/console/api/audit-events?action=tool_call.tested").json()
    assert [(e["actor"], e["tool"], e["error_code"]) for e in events] == [
        ("account", "calculate", "invalid_arguments"),
        ("account", "calculate", None),
    ]


def test_an_app_as_a_tool_cannot_be_tried_and_lists_where_it_is_used(client: TestClient) -> None:
    support = ready_app(client)
    csrf = signed_in(client)
    app, role = hr_app(client, csrf)
    body = {"app_id": app["id"], "run_as_role_id": role["id"], "name": "HR", "description": "Ask HR."}
    tool = client.post("/console/api/app-tools", json=body, headers=csrf).json()
    client.post(f"/console/api/apps/{support['id']}/tools", json={"tool": tool["tool_name"]}, headers=csrf)

    tried = client.post(f"/console/api/tools/{tool['tool_name']}/try", json={}, headers=csrf)
    assert tried.json()["code"] == "tool_needs_chat"
    [use] = client.get("/console/api/tools/usage").json()
    assert (use["source"], use["source_id"], use["app_name"]) == ("app", tool["id"], "Support")


def test_the_audit_log_exports_the_filtered_rows(client: TestClient) -> None:
    app = ready_app(client)
    csrf = signed_in(client)
    tools = f"/console/api/apps/{app['id']}/tools"
    for tool in ("calculate", "current_time"):
        client.post(tools, json={"tool": tool}, headers=csrf)

    answer = client.get("/console/api/audit-events/export?tool=calculate")

    assert answer.headers["content-type"].startswith("text/csv")
    assert "audit-log.csv" in answer.headers["content-disposition"]
    header, *rows = csv.reader(io.StringIO(answer.text.removeprefix("\ufeff")))
    assert [dict(zip(header, row, strict=True))["action"] for row in rows] == ["config.tool_attached"]
    client.cookies.clear()
    assert client.get("/console/api/audit-events/export").status_code == 401
