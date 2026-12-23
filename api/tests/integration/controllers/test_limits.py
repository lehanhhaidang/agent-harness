"""Ceilings of the installation and quotas of workspaces (spec P6-10)."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from tests.integration.controllers.test_system_admin import API, csrf, sign_up_visitor, workspace

pytestmark = pytest.mark.integration
MB = 1024 * 1024


@pytest.fixture
def visitor(client: TestClient) -> TestClient:
    return sign_up_visitor(client)


def set_limits(client: TestClient, **limits: object) -> None:
    answer = client.put(f"{API}/system/limits", json=limits, headers=csrf(client))
    assert answer.status_code == 200, answer.text


def set_quotas(client: TestClient, **quotas: int | None) -> dict:
    path = f"{API}/system/workspaces/{workspace(client, 'Mine')['id']}/quotas"
    answer = client.put(path, json=quotas, headers=csrf(client))
    assert answer.status_code == 200, answer.text
    return answer.json()


def add(client: TestClient, path: str, name: str) -> tuple[int, str | None]:
    answer = client.post(f"{API}/{path}", json={"name": name}, headers=csrf(client))
    return answer.status_code, answer.json().get("code")


def upload(client: TestClient, text: bytes, path: str = "knowledge-files") -> tuple[int, dict]:
    answer = client.post(f"{API}/{path}", files={"file": ("a.txt", text)}, headers=csrf(client))
    return answer.status_code, answer.json()


def test_ceilings_apply_at_once_and_only_the_system_admin_sets_them(client: TestClient, visitor: TestClient) -> None:
    defaults = client.get(f"{API}/system/limits").json()
    assert (defaults["max_file_mb"], defaults["quotas"]["agents"], defaults["rates"]["max_active_runs"]) == (100, 0, 0)

    set_limits(client, max_file_mb=5, rates={"messages_per_end_user_per_minute": 7}, deployments_per_agent=1)

    limits = visitor.get(f"{API}/workspace/upload-limits").json()
    assert (limits["ceiling_mb"], limits["max_file_mb"]) == (5, 5)
    app_id = visitor.post(f"{API}/apps", json={"name": "Support"}, headers=csrf(visitor)).json()["id"]
    first = visitor.post(f"{API}/apps/{app_id}/deployments", json={"kind": "api", "name": "One"}, headers=csrf(visitor))
    path = f"{API}/deployments/{first.json()['id']}/rate-limits"
    assert visitor.get(path).json()["effective"]["messages_per_end_user_per_minute"] == 7
    assert visitor.get(f"{API}/system/limits").status_code == 404
    assert client.put(f"{API}/system/limits", json={"max_file_mb": 500}, headers=csrf(client)).status_code == 422


def test_a_workspace_stops_at_its_quotas(client: TestClient, visitor: TestClient) -> None:
    set_limits(client, quotas={"agents": 1, "knowledge_bases": 1})

    assert add(visitor, "apps", "One")[0] == 201
    assert add(visitor, "apps", "Two") == (422, "agent_quota_reached")
    assert add(visitor, "knowledge-bases", "One")[0] == 201
    assert add(visitor, "knowledge-bases", "Two") == (422, "knowledge_base_quota_reached")

    # Its own values come first, and 0 lifts the default.
    report = set_quotas(client, agents=0, knowledge_bases=2)
    assert (report["own"]["agents"], report["defaults"]["agents"], report["usage"]["agents"]) == (
        0,
        1,
        {"used": 1, "limit": None},
    )
    assert add(visitor, "apps", "Two")[0] == 201
    assert add(visitor, "knowledge-bases", "Two")[0] == 201

    # Back to the default: nothing is removed, only additions stop.
    set_quotas(client)
    assert add(visitor, "apps", "Three") == (422, "agent_quota_reached")
    assert visitor.get(f"{API}/workspace/usage").json()["agents"] == {"used": 2, "limit": 1}


def test_documents_and_storage_have_quotas(client: TestClient, visitor: TestClient) -> None:
    kb_id = visitor.post(f"{API}/knowledge-bases", json={"name": "Docs"}, headers=csrf(visitor)).json()["id"]
    set_quotas(client, documents=1, storage_mb=1)
    documents = f"knowledge-bases/{kb_id}/documents"

    assert upload(visitor, b"x" * (MB // 2), documents)[0] == 201
    assert upload(visitor, b"small", documents)[1]["code"] == "document_quota_reached"
    assert upload(visitor, b"x" * MB)[1]["code"] == "storage_quota_reached"
    status, pending = upload(visitor, b"y" * (MB // 4))
    assert status == 201

    # A file already counts when it becomes a document, so only the number of documents is checked.
    body = {"file_ids": [pending["id"]]}
    refused = visitor.post(f"{API}/{documents}/from-files", json=body, headers=csrf(visitor))
    assert refused.json()["code"] == "document_quota_reached"
    status, problem = upload(visitor, b"z" * (MB // 2), "workflow-resources/files")
    assert (status, "storage_quota_reached" in str(problem)) == (422, True)

    usage = visitor.get(f"{API}/workspace/usage").json()
    assert usage["documents"] == {"used": 1, "limit": 1}
    assert usage["storage_bytes"] == {"used": MB // 2 + MB // 4, "limit": MB}


def test_requests_at_the_same_moment_do_not_pass_a_quota(client: TestClient, visitor: TestClient) -> None:
    set_quotas(client, agents=3)

    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda n: add(visitor, "apps", f"Agent {n}")[0], range(8)))

    assert sorted(answers) == [201] * 3 + [422] * 5
