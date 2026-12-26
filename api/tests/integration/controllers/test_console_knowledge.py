"""Knowledge bases, document uploads, read access, and upload limits through the Admin API."""

from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import create_app
from configs import DawkeepSettings

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "Owner-password1"}
PDF = b"%PDF-1.7\nhello"


@pytest.fixture
def files_root(tmp_path: Path) -> Path:
    return tmp_path / "files"


@pytest.fixture
def client(integration_settings: DawkeepSettings, files_root: Path) -> Iterator[TestClient]:
    settings = integration_settings.model_copy(update={"STORAGE_FILES_ROOT": str(files_root)})
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def signed_in(client: TestClient) -> dict[str, str]:
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}
    client.put("/console/api/system/limits", json={"max_file_mb": 20}, headers=csrf)
    return csrf


def create_kb(client: TestClient, csrf: dict[str, str], name: str = "HR") -> dict:
    response = client.post("/console/api/knowledge-bases", json={"name": name}, headers=csrf)
    assert response.status_code == 201, response.text
    return response.json()


def upload(client: TestClient, csrf: dict[str, str], kb_id: str, name: str = "policy.pdf", data: bytes = PDF):
    return client.post(f"/console/api/knowledge-bases/{kb_id}/documents", files={"file": (name, data)}, headers=csrf)


def test_create_update_and_list(client: TestClient) -> None:
    csrf = signed_in(client)
    kb = create_kb(client, csrf)

    assert kb["chunking"] == {"mode": "general", "max_chars": 500, "overlap_chars": 50}
    assert "retrieval" not in kb
    assert kb["document_count"] == 0

    body = {**kb, "name": "HR policies", "chunking": {"mode": "general", "max_chars": 800, "overlap_chars": 80}}
    updated = client.put(f"/console/api/knowledge-bases/{kb['id']}", json=body, headers=csrf).json()
    assert (updated["name"], updated["chunking"]["max_chars"]) == ("HR policies", 800)

    switched = {**body, "chunking": {"mode": "parent_child"}}
    updated_mode = client.put(f"/console/api/knowledge-bases/{kb['id']}", json=switched, headers=csrf)
    assert (updated_mode.status_code, updated_mode.json()["chunking"]["mode"]) == (200, "parent_child")

    duplicate = client.post("/console/api/knowledge-bases", json={"name": "HR policies"}, headers=csrf)
    assert (duplicate.status_code, duplicate.json()["code"]) == (409, "knowledge_base_name_taken")
    assert [k["name"] for k in client.get("/console/api/knowledge-bases").json()] == ["HR policies"]


def test_upload_list_disable_and_delete_documents(client: TestClient, files_root: Path) -> None:
    csrf = signed_in(client)
    kb = create_kb(client, csrf)

    response = upload(client, csrf, kb["id"], "C:\\Users\\me\\Báo cáo.pdf")
    assert response.status_code == 201, response.text
    doc = response.json()
    assert (doc["name"], doc["extension"], doc["status"]) == ("Báo cáo.pdf", "pdf", "queued")
    assert len(list(files_root.rglob("*.pdf"))) == 1

    base = f"/console/api/knowledge-bases/{kb['id']}/documents/{doc['id']}"
    assert client.put(f"{base}/enabled", json={"enabled": False}, headers=csrf).json()["enabled"] is False
    assert client.get(f"{base}/segments").json() == {"items": [], "total": 0}

    assert client.delete(base, headers=csrf).status_code == 204
    assert client.get(base).json()["code"] == "document_not_found"
    assert list(files_root.rglob("*.pdf")) == []


def stored(files_root: Path) -> set[Path]:
    """Stored files; the Setup Agent's guide pages are there from the first setup on (spec P4-03)."""
    return {p for p in files_root.rglob("*") if p.is_file()} if files_root.exists() else set()


def test_uploads_are_checked(client: TestClient, files_root: Path) -> None:
    csrf = signed_in(client)
    kb = create_kb(client, csrf)
    before = stored(files_root)

    renamed = upload(client, csrf, kb["id"], "evil.pdf", b"MZ\x90\x00")
    assert (renamed.status_code, renamed.json()["code"]) == (415, "file_content_mismatch")
    unlisted = upload(client, csrf, kb["id"], "tool.exe", b"MZ")
    assert (unlisted.status_code, unlisted.json()["code"]) == (415, "file_type_not_allowed")
    empty = upload(client, csrf, kb["id"], "empty.txt", b"")
    assert (empty.status_code, empty.json()["code"]) == (422, "empty_file")
    too_big = upload(client, csrf, kb["id"], "big.txt", b"x" * (20 * 1024 * 1024 + 1))
    assert (too_big.status_code, too_big.json()["code"]) == (413, "file_too_large")
    missing = upload(client, csrf, "00000000-0000-7000-8000-000000000000")
    assert missing.json()["code"] == "knowledge_base_not_found"
    assert stored(files_root) == before


def test_workspace_upload_limits(client: TestClient) -> None:
    csrf = signed_in(client)
    defaults = client.get("/console/api/workspace/upload-limits").json()
    assert (defaults["max_file_mb"], defaults["ceiling_mb"]) == (20, 20)
    assert defaults["allowed_extensions"] == defaults["supported_extensions"]

    saved = client.put(
        "/console/api/workspace/upload-limits", json={"max_file_mb": 1, "allowed_extensions": ["pdf"]}, headers=csrf
    ).json()
    assert (saved["max_file_mb"], saved["allowed_extensions"]) == (1, ["pdf"])

    over = client.put(
        "/console/api/workspace/upload-limits", json={"max_file_mb": 21, "allowed_extensions": ["pdf"]}, headers=csrf
    )
    assert (over.status_code, over.json()["code"]) == (422, "invalid_upload_limits")

    kb = create_kb(client, csrf)
    text_refused = upload(client, csrf, kb["id"], "notes.txt", b"hello")
    assert text_refused.json()["code"] == "file_type_not_allowed"


def test_knowledge_endpoints_need_a_session(client: TestClient) -> None:
    assert client.get("/console/api/knowledge-bases").status_code == 401
    assert client.get("/console/api/workspace/upload-limits").status_code == 401


def test_search_mode_and_reindex(client: TestClient) -> None:
    csrf = signed_in(client)
    kb = create_kb(client, csrf)
    assert kb["search_mode"] == "full_text"
    doc = upload(client, csrf, kb["id"]).json()
    assert doc["warnings"] == []

    reindexed = client.post(f"/console/api/knowledge-bases/{kb['id']}/documents/{doc['id']}/reindex", headers=csrf)

    assert (reindexed.status_code, reindexed.json()["status"]) == (200, "queued")


def test_retrieval_test_checks_its_question(client: TestClient) -> None:
    csrf = signed_in(client)
    kb = create_kb(client, csrf)
    url = f"/console/api/knowledge-bases/{kb['id']}/retrieval-test"

    found = client.post(url, json={"query": "nghỉ phép"}, headers=csrf)
    assert found.status_code == 200
    assert found.json() == {"method": "full_text", "warnings": [], "chunks": [], "relations": []}

    assert client.post(url, json={"query": ""}, headers=csrf).status_code == 422
    missing = f"/console/api/knowledge-bases/{uuid4()}/retrieval-test"
    assert client.post(missing, json={"query": "x"}, headers=csrf).status_code == 404


def test_a_knowledge_graph_is_off_and_needs_models_to_turn_on(client: TestClient) -> None:
    csrf = signed_in(client)
    kb = create_kb(client, csrf)
    url = f"/console/api/knowledge-bases/{kb['id']}/graph"

    state = client.get(url).json()
    assert (state["enabled"], state["provider"], state["passages"]) == (False, None, 0)

    turned_on = {"enabled": True, "provider": "openai", "model": "small"}
    refused = client.put(url, json=turned_on, headers=csrf)
    assert (refused.status_code, refused.json()["code"]) == (422, "invalid_graph_settings")
    assert "embedding" in refused.json()["message"]
    assert client.post(f"{url}/rebuild", headers=csrf).status_code == 422

    draft = client.put(url, json={**turned_on, "enabled": False, "guidance": " - Party "}, headers=csrf).json()
    assert (draft["enabled"], draft["model"], draft["guidance"]) == (False, "small", "- Party")

    missing = f"/console/api/knowledge-bases/{uuid4()}/graph"
    assert client.get(missing).status_code == 404
    assert client.put(url, json=turned_on).status_code == 403


WIZARD_TEXT = "\n\n".join(f"Đoạn {i}. Nhân viên được nghỉ phép theo quy định số {i}." for i in range(30))


def test_the_wizard_uploads_previews_and_adds_files(client: TestClient) -> None:
    csrf = signed_in(client)
    files = client.post(
        "/console/api/knowledge-files", files={"file": (r"C:\tmp\rules.txt", WIZARD_TEXT.encode())}, headers=csrf
    )
    assert files.status_code == 201
    pending = files.json()
    assert (pending["name"], pending["extension"]) == ("rules.txt", "txt")

    general = client.post(
        f"/console/api/knowledge-files/{pending['id']}/chunk-preview",
        json={"chunking": {"mode": "general", "max_chars": 120, "overlap_chars": 0}},
        headers=csrf,
    ).json()
    assert general["total_chunks"] > 10
    assert len(general["chunks"]) == 10
    assert general["chunks"][0]["content"].startswith("Đoạn 0.")
    assert general["chunks"][0]["children"] == []
    parent = client.post(
        f"/console/api/knowledge-files/{pending['id']}/chunk-preview",
        json={"chunking": {"mode": "parent_child", "parent_max_chars": 400, "child_max_chars": 80}},
        headers=csrf,
    ).json()
    assert parent["chunks"][0]["children"]
    bad = client.post(
        f"/console/api/knowledge-files/{pending['id']}/chunk-preview",
        json={"chunking": {"mode": "general", "max_chars": 10}},
        headers=csrf,
    )
    assert bad.status_code == 422

    kb = create_kb(client, csrf)
    added = client.post(
        f"/console/api/knowledge-bases/{kb['id']}/documents/from-files",
        json={"file_ids": [pending["id"]]},
        headers=csrf,
    )
    assert added.status_code == 201
    assert [(d["name"], d["status"]) for d in added.json()] == [("rules.txt", "queued")]
    again = client.post(
        f"/console/api/knowledge-bases/{kb['id']}/documents/from-files",
        json={"file_ids": [pending["id"]]},
        headers=csrf,
    )
    assert (again.status_code, again.json()["code"]) == (404, "pending_file_not_found")
    assert client.delete(f"/console/api/knowledge-files/{pending['id']}", headers=csrf).status_code == 404


def test_a_discarded_file_is_gone_and_an_unreadable_file_is_explained(client: TestClient, files_root: Path) -> None:
    csrf = signed_in(client)
    before = stored(files_root)
    text = client.post("/console/api/knowledge-files", files={"file": ("a.txt", b"Hello")}, headers=csrf).json()
    assert client.delete(f"/console/api/knowledge-files/{text['id']}", headers=csrf).status_code == 204
    assert stored(files_root) == before

    scan = (Path(__file__).resolve().parents[2] / "fixtures" / "documents" / "scan_no_text.pdf").read_bytes()
    pdf = client.post("/console/api/knowledge-files", files={"file": ("scan.pdf", scan)}, headers=csrf).json()
    unreadable = client.post(
        f"/console/api/knowledge-files/{pdf['id']}/chunk-preview", json={"chunking": {"mode": "general"}}, headers=csrf
    )
    assert (unreadable.status_code, unreadable.json()["code"]) == (422, "unreadable_file")


def test_property_fields_values_and_conditions_through_the_api(client: TestClient) -> None:
    csrf = signed_in(client)
    kb = create_kb(client, csrf)
    assert kb["property_fields"] == []
    url = f"/console/api/knowledge-bases/{kb['id']}"
    fields = [{"name": "status", "type": "text"}, {"name": "price", "type": "number"}]

    saved = client.put(f"{url}/property-fields", json={"fields": fields}, headers=csrf)
    assert saved.json()["property_fields"] == fields
    bad = client.put(f"{url}/property-fields", json={"fields": [{"name": "Bad name", "type": "text"}]}, headers=csrf)
    assert (bad.status_code, bad.json()["code"]) == (422, "invalid_knowledge_settings")
    renamed = client.put(url, json={"name": "HR 2"}, headers=csrf).json()
    assert renamed["property_fields"] == fields  # the settings form does not send them

    docs = [upload(client, csrf, kb["id"], f"{n}.pdf").json() for n in "ab"]
    assert docs[0]["properties"] == {}
    change = {"document_ids": [d["id"] for d in docs], "values": {"status": "active", "price": 5}}
    changed = client.put(f"{url}/document-properties", json=change, headers=csrf)
    assert [d["properties"] for d in changed.json()] == [{"status": "active", "price": 5}] * 2
    wrong = {**change, "values": {"price": "five"}}
    assert client.put(f"{url}/document-properties", json=wrong, headers=csrf).status_code == 422

    app = client.post(
        "/console/api/apps", json={"name": "Helper", "model": {"provider": "openai", "model": "m"}}, headers=csrf
    ).json()
    condition = {"field": "status", "operator": "in", "value": ["active"], "or_empty": True}
    filters = [{"knowledge_base_id": kb["id"], "conditions": [condition]}]
    knowledge = f"/console/api/apps/{app['id']}/knowledge"
    linked = client.put(knowledge, json={"knowledge_base_ids": [kb["id"]], "filters": filters}, headers=csrf)
    assert linked.status_code == 200, linked.text
    assert client.get(knowledge).json()["filters"] == filters

    in_use = client.put(f"{url}/property-fields", json={"fields": fields[1:]}, headers=csrf)
    assert (in_use.status_code, in_use.json()["code"]) == (409, "property_field_in_use")
    assert (in_use.json()["field"], in_use.json()["used_by"]) == ("status", ["Helper"])

    test = {"query": "leave", "filters": [condition]}
    assert client.post(f"{url}/retrieval-test", json=test, headers=csrf).status_code == 200
    unknown = {"query": "leave", "filters": [{**condition, "field": "team"}]}
    assert client.post(f"{url}/retrieval-test", json=unknown, headers=csrf).status_code == 422
