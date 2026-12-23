"""Custom tool endpoints end to end (spec P3-04, items 1-8), against real PostgreSQL and Redis.

No call leaves the machine: documents are sent as text, and every URL either stays unused or
points at an internal address, which is refused.
"""

import json

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "Owner-password1"}
SECRET = "shop-key-0123456789"


def signed_in(client: TestClient) -> dict[str, str]:
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


def shop(*paths: str) -> str:
    return json.dumps(
        {
            "openapi": "3.0.3",
            "info": {"title": "Shop", "version": "1"},
            "servers": [{"url": "https://api.shop.example.com"}],
            "paths": {
                path: {
                    "get": {
                        "operationId": path.strip("/"),
                        "description": f"Read {path}",
                        "responses": {"200": {"description": "ok"}},
                    }
                }
                for path in paths
            },
        }
    )


def import_body(document: str, operations: list[str]) -> dict:
    return {
        "name": "Shop",
        "document": document,
        "server_url": "https://api.shop.example.com",
        "operations": operations,
        "auth": {"type": "bearer", "value": SECRET},
    }


def test_preview_save_list_read_and_delete_an_import(client: TestClient, migrated_engine: Engine) -> None:
    csrf = signed_in(client)

    preview = client.post(
        "/console/api/tool-imports/preview", json={"name": "Shop", "document": shop("/orders", "/stock")}, headers=csrf
    )
    assert preview.status_code == 200
    assert [o["tool_name"] for o in preview.json()["operations"]] == ["shop__orders", "shop__stock"]

    created = client.post(
        "/console/api/tool-imports", json=import_body(shop("/orders", "/stock"), ["orders"]), headers=csrf
    )
    assert created.status_code == 201
    body = created.json()
    assert [o["tool_name"] for o in body["operations"]] == ["shop__orders"]
    assert body["auth"]["type"] == "bearer"
    assert body["auth"]["value"] != SECRET
    with migrated_engine.connect() as conn:
        stored = conn.execute(text("SELECT encrypted_auth FROM tool_imports")).scalar_one()
    assert SECRET not in stored

    listed = client.get("/console/api/tool-imports").json()
    assert [(i["name"], i["source"]) for i in listed] == [("Shop", "openapi")]
    import_id = body["id"]
    assert client.get(f"/console/api/tool-imports/{import_id}").json()["auth"] == body["auth"]

    diff = client.put(
        f"/console/api/tool-imports/{import_id}/preview", json={"document": shop("/stock")}, headers=csrf
    ).json()
    assert (diff["removed"], [o["operation_id"] for o in diff["added"]]) == (["orders"], ["stock"])

    assert client.delete(f"/console/api/tool-imports/{import_id}", headers=csrf).status_code == 204
    assert client.get(f"/console/api/tool-imports/{import_id}").json()["code"] == "tool_import_not_found"


def test_import_errors(client: TestClient) -> None:
    csrf = signed_in(client)

    invalid = client.post(
        "/console/api/tool-imports/preview", json={"name": "X", "document": '{"openapi": "3.0.3"}'}, headers=csrf
    )
    blocked = client.post(
        "/console/api/tool-imports",
        json={**import_body(shop("/orders"), ["orders"]), "server_url": "http://169.254.169.254"},
        headers=csrf,
    )
    empty = client.post("/console/api/tool-imports", json=import_body(shop("/orders"), ["nope"]), headers=csrf)
    by_url = client.post(
        "/console/api/tool-imports/preview", json={"name": "X", "url": "http://10.0.0.1/openapi.json"}, headers=csrf
    )
    external = shop("/orders").replace('"description": "ok"', '"$ref": "http://169.254.169.254/x"')
    refused = client.post("/console/api/tool-imports/preview", json={"name": "X", "document": external}, headers=csrf)

    assert (invalid.status_code, invalid.json()["code"]) == (422, "openapi_invalid")
    assert (blocked.status_code, blocked.json()["code"]) == (422, "blocked_address")
    assert empty.json()["code"] == "openapi_no_operations"
    assert by_url.json()["code"] == "blocked_address"
    assert refused.json()["code"] == "openapi_invalid"


def test_create_and_update_an_http_tool(client: TestClient) -> None:
    csrf = signed_in(client)
    form = {
        "name": "Weather",
        "description": "Current weather for a city.",
        "method": "GET",
        "url": "https://weather.example.com/v1/{city}/now",
        "parameters": [{"name": "city", "type": "string", "required": True, "location": "path"}],
        "headers": {"X-Team-Key": "team-secret-12345"},
    }

    created = client.post("/console/api/http-tools", json=form, headers=csrf)
    assert created.status_code == 201
    body = created.json()
    assert (body["source"], body["identifier"]) == ("http", "http__weather")
    assert [o["tool_name"] for o in body["operations"]] == ["http__weather"]
    assert body["headers"]["X-Team-Key"] != "team-secret-12345"

    updated = client.put(
        f"/console/api/http-tools/{body['id']}", json={**form, "description": "Weather now."}, headers=csrf
    )
    assert updated.json()["operations"][0]["description"] == "Weather now."

    invalid = client.post("/console/api/http-tools", json={**form, "name": "Other", "parameters": []}, headers=csrf)
    taken = client.post("/console/api/http-tools", json=form, headers=csrf)
    assert (invalid.status_code, invalid.json()["code"]) == (422, "http_tool_invalid")
    assert (taken.status_code, taken.json()["code"]) == (409, "tool_name_taken")


def test_custom_tool_endpoints_need_a_session(client: TestClient) -> None:
    assert client.get("/console/api/tool-imports").status_code == 401
