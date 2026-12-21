"""Exercise portable packages, table revision checks and file downloads with real storage."""

from datetime import timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from adapters.workflows.resource_http import GuardedResourceHttp
from extensions.application_services import ApplicationServices
from libs.clock import utcnow
from services.workflows import resources
from services.workflows.resources import WebResponse
from tests.integration.controllers.test_workflow_runs import BASE, by_key, edge, node, run, setup, workflow

RES = "/console/api/workflow-resources"


def test_import_requires_fresh_preview_and_creates_one_disabled_copy(client: TestClient) -> None:
    csrf, _ = setup(client, [])
    key = workflow(client, csrf, [node("start", "start"), node("end", "end")], [edge("start", "end")])
    package = client.get(f"{RES}/packages/{key}").json()
    preview = client.post(f"{RES}/preview", json=package, headers=csrf)
    assert preview.status_code == 200, preview.text
    assert len(client.get(BASE).json()) == 1
    request = {
        "package": package,
        "request_id": str(uuid4()),
        "mapping": {},
        "preview_id": preview.json()["preview_id"],
    }
    stale = client.post(f"{RES}/import", json={**request, "package": {**package, "name": "changed"}}, headers=csrf)
    assert stale.json()["detail"]["code"] == "import_preview_stale"
    result = client.post(f"{RES}/import", json=request, headers=csrf)
    assert result.status_code == 200, result.text
    assert client.post(f"{RES}/import", json=request, headers=csrf).json() == result.json()
    assert len(client.get(BASE).json()) == 2
    copy = client.get(f"{BASE}/{result.json()}").json()
    assert copy["draft"] == package["graph"]
    assert not copy["enabled"]
    assert copy["published_version"] is None
    package["graph"]["nodes"][0]["settings"] = {"authorization": "sample"}
    denied = client.post(f"{RES}/preview", json=package, headers=csrf)
    assert denied.json()["detail"]["code"] == "secret_in_package"
    assert "sample" not in denied.text


def test_table_upsert_revision_and_csv_export(client: TestClient) -> None:
    csrf, _ = setup(client, [])
    schema = {"name": "Customers", "key": "id", "columns": {"id": "string", "score": "number"}}
    table = client.post(f"{RES}/tables", json=schema, headers=csrf).json()
    source = {"node_key": "start", "port": "out", "path": ["body", "rows"]}
    nodes = [
        node("start", "start"),
        node("save", "data_table", table_id=table["id"], operation="upsert", source=source),
        node(
            "csv",
            "convert_to_file",
            source={"node_key": "save", "port": "out", "path": ["items"]},
            columns=["id", "score"],
        ),
        node("end", "end"),
    ]
    key = workflow(client, csrf, nodes, [edge("start", "save"), edge("save", "csv"), edge("csv", "end")])
    row = {"id": "A", "score": 2}
    first = by_key(run(client, csrf, key, body={"rows": [row]}))
    assert first["save"]["status"] == "succeeded", first
    ref = first["csv"]["outputs"]["items"][0]["json"]["file"]
    csv = client.get(f"{RES}/files/{ref['file_id']}")
    assert csv.content.decode("utf-8-sig").splitlines() == ["id,score", "A,2"]
    stored = first["save"]["outputs"]["items"][0]["json"]
    edited = {**stored, "score": 3}
    second = by_key(run(client, csrf, key, body={"rows": [edited]}))
    assert second["save"]["outputs"]["items"][0]["json"]["_status"] == "updated"
    conflict = by_key(run(client, csrf, key, body={"rows": [edited]}))
    assert conflict["save"]["error_code"] == "row_conflict"
    package = client.get(f"{RES}/packages/{key}").json()
    assert table["id"] not in str(package)
    assert package["dependencies"][0]["kind"] == "table_id"


def test_uploaded_csv_preserves_empty_cells_and_original_row(client: TestClient) -> None:
    csrf, _ = setup(client, [])
    upload = client.post(f"{RES}/files", headers=csrf, files={"file": ("rows.csv", b"id,name\n42,\n", "text/csv")})
    assert upload.status_code == 200, upload.text
    nodes = [
        node("start", "start"),
        node("read", "extract_from_file", file_id=upload.json()["file_id"]),
        node("end", "end"),
    ]
    key = workflow(client, csrf, nodes, [edge("start", "read"), edge("read", "end")])
    result = by_key(run(client, csrf, key))
    assert result["read"]["outputs"]["items"][0]["json"] == {"id": "42", "name": "", "_row": 2, "_sheet": ""}


def test_repeated_cursor_stops_before_downstream_steps(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    csrf, _ = setup(client, [])
    calls = []

    def request(
        _self: GuardedResourceHttp, _method: str, url: str, _headers: dict[str, str], _body: dict[str, Any] | None
    ) -> WebResponse:
        calls.append(url)
        return WebResponse(200, {}, b'{"next":"again"}')

    monkeypatch.setattr(GuardedResourceHttp, "request", request)
    url = "https://example.com/feed"
    nodes = [
        node("start", "start"),
        node("feed", "http_request", url=url, pages=3, next_path=["next"], cursor_param="cursor"),
        node("end", "end"),
    ]
    key = workflow(client, csrf, nodes, [edge("start", "feed"), edge("feed", "end")])
    result = by_key(run(client, csrf, key))
    assert result["feed"]["error_code"] == "pagination_cycle"
    assert "end" not in result
    assert calls == [url, url + "?cursor=again"]


def test_file_retention_removes_expired_bytes_and_metadata(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    csrf, _ = setup(client, [])
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    storage = services.workflow_resources
    now = utcnow()
    monkeypatch.setattr(resources, "utcnow", lambda: now - timedelta(days=storage.limits.retention_days + 1))
    old = client.post(f"{RES}/files", headers=csrf, files={"file": ("old.csv", b"id", "text/csv")}).json()
    monkeypatch.setattr(resources, "utcnow", lambda: now)
    active = client.post(f"{RES}/files", headers=csrf, files={"file": ("active.csv", b"id", "text/csv")}).json()
    assert storage.purge_expired() == 1
    assert storage.purge_expired() == 0
    assert client.get(f"{RES}/files/{old['file_id']}").status_code != 200
    assert client.get(f"{RES}/files/{active['file_id']}").content == b"id"
