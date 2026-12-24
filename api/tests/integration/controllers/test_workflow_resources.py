"""Exercise portable packages, table revision checks and file downloads with real storage."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from itertools import pairwise
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from adapters.workflows.resource_http import GuardedResourceHttp
from enums.workflows import Keep, RunTrigger
from extensions.application_services import ApplicationServices
from libs.clock import utcnow
from repositories.workflows import resource_repository
from services.workflows import resources
from services.workflows.resources import ResourceStore, WebResponse
from services.workflows.run_contracts import NewRun, NodeFailedError, RunRecord, WorkflowRunId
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


def test_an_uploaded_file_can_be_named_without_downloading_it(client: TestClient) -> None:
    csrf, _ = setup(client, [])
    upload = {"file": ("hồ sơ.md", b"# Hi", "text/markdown")}
    saved = client.post(f"{RES}/files", files=upload, headers=csrf).json()

    info = client.get(f"{RES}/files/{saved['file_id']}/info")

    assert info.status_code == 200, info.text
    assert info.json() == saved
    assert info.json()["name"] == "hồ sơ.md"
    missing = client.get(f"{RES}/files/{uuid4()}/info")
    assert missing.status_code == 422
    assert missing.json()["detail"]["code"] == "file_missing"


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
        _self: GuardedResourceHttp, _method: str, url: str, _headers: dict, _body: dict | None, _auth: None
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
    monkeypatch.setattr(resources, "utcnow", lambda: now - timedelta(days=storage.limits.retention_days() + 1))
    old = client.post(f"{RES}/files", headers=csrf, files={"file": ("old.csv", b"id", "text/csv")}).json()
    monkeypatch.setattr(resources, "utcnow", lambda: now)
    active = client.post(f"{RES}/files", headers=csrf, files={"file": ("active.csv", b"id", "text/csv")}).json()
    assert storage.purge_expired() == 1
    assert storage.purge_expired() == 0
    assert client.get(f"{RES}/files/{old['file_id']}").status_code != 200
    assert client.get(f"{RES}/files/{active['file_id']}").content == b"id"


def test_an_uploaded_file_stays_while_a_draft_or_published_workflow_reads_it(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    csrf, _ = setup(client, [])
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    storage = services.workflow_resources
    now = utcnow()

    def upload(name: str) -> str:
        return client.post(f"{RES}/files", headers=csrf, files={"file": (name, b"id", "text/csv")}).json()["file_id"]

    def sweep(days: int) -> int:
        monkeypatch.setattr(resources, "utcnow", lambda: now + timedelta(days=days))
        return storage.purge_expired()

    def reading(file_id: str) -> list[dict]:
        return [node("start", "start"), node("read", "extract_from_file", file_id=file_id), node("end", "end")]

    edges = [edge("start", "read"), edge("read", "end")]
    first, second, unused = upload("first.csv"), upload("second.csv"), upload("unused.csv")
    key = workflow(client, csrf, reading(first), edges)
    assert client.post(f"{BASE}/{key}/publish", headers=csrf).status_code == 201
    graph = {"version": 1, "nodes": reading(second), "edges": edges}
    assert client.put(f"{BASE}/{key}/draft", json={"graph": graph}, headers=csrf).status_code == 200

    # The published version reads the first file, the draft the second.
    assert sweep(20) == 0
    assert sweep(40) == 1
    status = {name: client.get(f"{RES}/files/{name}").status_code for name in (first, second, unused)}
    assert (status[first], status[second]) == (200, 200)
    assert status[unused] != 200

    # Once nothing reads the first file, it goes after its usual time.
    assert client.post(f"{BASE}/{key}/publish", headers=csrf).status_code == 201
    assert sweep(75) == 1
    assert client.get(f"{RES}/files/{first}").status_code != 200
    assert client.get(f"{RES}/files/{second}").status_code == 200


def _page_sync(client: TestClient, csrf: dict[str, str], pages: int) -> tuple[str, str]:
    schema = {"name": "Remote", "key": "id", "columns": {"id": "string"}}
    table = client.post(f"{RES}/tables", json=schema, headers=csrf).json()["id"]

    def source(key: str) -> dict:
        return {"node_key": key, "port": "out", "path": ["items"]}

    nodes = [
        node("start", "start"),
        node(
            "feed",
            "http_request",
            url="https://example.com/feed",
            pages=pages,
            next_path=["next"],
            cursor_param="cursor",
        ),
        node("rows", "split_out", source=source("feed"), path=["body", "keys"], target="id", keep=False),
        node("save", "data_table", source=source("rows"), operation="upsert", table_id=table),
        node("csv", "convert_to_file", source=source("save"), columns=["id"]),
        node("end", "end"),
    ]
    key = workflow(client, csrf, nodes, [edge(a["key"], b["key"]) for a, b in pairwise(nodes)])
    query = workflow(
        client,
        csrf,
        [node("start", "start"), node("find", "data_table", operation="search", table_id=table), node("end", "end")],
        [edge("start", "find"), edge("find", "end")],
    )
    return key, query


@pytest.mark.parametrize(
    ("pages", "cursor", "failure"),
    [(2, None, None), (2, "second", "pagination_cycle"), (1, None, "page_limit_exceeded")],
)
def test_page_sync_and_export(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, pages: int, cursor: str | None, failure: str | None
) -> None:
    csrf, _ = setup(client, [])
    key, query = _page_sync(client, csrf, pages)
    calls = []
    url = "https://example.com/feed"

    def request(
        _self: GuardedResourceHttp, _method: str, url: str, _headers: dict, _body: dict | None, _auth: None
    ) -> WebResponse:
        calls.append(url)
        if "?" in url:
            return WebResponse(200, {}, json.dumps({"keys": ["C"], "next": cursor}).encode())
        return WebResponse(200, {}, b'{"keys":["A","B"],"next":"second"}')

    monkeypatch.setattr(GuardedResourceHttp, "request", request)
    for expected in ("inserted", "unchanged"):
        calls.clear()
        result = run(client, csrf, key)
        steps = by_key(result)
        assert calls == [url, url + "?cursor=second"][:pages]
        stored = by_key(run(client, csrf, query))["find"]["outputs"]["items"]
        if failure:
            assert steps["feed"]["error_code"] == failure
            assert "save" not in steps
            assert "csv" not in steps
            assert stored == []
            return
        assert result["status"] == "succeeded", steps
        assert sorted(row["json"]["id"] for row in stored) == ["A", "B", "C"]
        saved = steps["save"]["outputs"]["items"]
        assert [row["json"]["_status"] for row in saved] == [expected] * 3
        origins = [row["sources"][0] for row in saved]
        assert [o["index"] for o in origins] == [0, 0, 1]
        assert all(o["item_id"] == steps["feed"]["outputs"]["items"][o["index"]]["id"] for o in origins)
        (exported,) = steps["csv"]["outputs"]["items"]
        assert exported["sources"] == origins
        file_id = exported["json"]["file"]["file_id"]
        assert client.get(f"{RES}/files/{file_id}").content.splitlines() == [b"id", b"A", b"B", b"C"]


def two_open_runs(client: TestClient) -> tuple[ResourceStore, list[RunRecord]]:
    csrf, _ = setup(client, [])
    services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
    key = workflow(client, csrf, [node("start", "start"), node("end", "end")], [edge("start", "end")])
    assert client.post(f"{BASE}/{key}/publish", headers=csrf).status_code == 201
    started = client.post(f"{BASE}/{key}/runs", json={}, headers=csrf).json()
    store = services.workflow_runs.runs
    done = store.load(WorkflowRunId(UUID(started["run_id"])))
    assert done
    # Made in the store, not started: a started one would already have ended here.
    new = NewRun(done.summary.workflow_id, 1, RunTrigger.SCHEDULE, done.graph, {}, None)
    runs = [store.load(store.create(done.workspace_id, new)) for _ in range(2)]
    assert runs[0]
    assert runs[1]
    return services.workflow_resources.store, [runs[0], runs[1]]


def test_only_duplicate_claims_are_skipped(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    store, runs = two_open_runs(client)
    barrier = Barrier(2)

    def claim(record: RunRecord) -> bool:
        barrier.wait(timeout=10)
        return store.claim(record.workspace_id, record.summary.id, "feed", "A")

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(claim, runs)) == [False, True]
    monkeypatch.setattr(resource_repository, "_digest", lambda _value: None)
    with pytest.raises(IntegrityError):
        store.claim(runs[0].workspace_id, runs[0].summary.id, "feed", "B")


def test_only_one_of_two_runs_at_once_raises_a_mark(client: TestClient) -> None:
    store, runs = two_open_runs(client)

    def both(value: int) -> list[str]:
        barrier = Barrier(2)

        def raise_mark(record: RunRecord) -> str:
            barrier.wait(timeout=10)
            try:
                store.newer(record.workspace_id, record.summary.id, "new", Keep.HIGHER, [Decimal(value)])
            except NodeFailedError as error:
                return error.code
            return "raised"

        with ThreadPoolExecutor(max_workers=2) as pool:
            return sorted(pool.map(raise_mark, runs))

    assert both(1) == ["mark_busy", "raised"], "the step's first mark"
    assert both(2) == ["mark_busy", "raised"], "a mark that already exists"
