"""Every route has a limit on its body, checked before the handler, signing in, or the database."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app import create_app
from configs import HarnessSettings
from controllers.body_limits import MB

UPLOADS = {
    "/console/api/evaluation/question-sets",
    "/console/api/knowledge-bases/{kb_id}/documents",
    "/console/api/knowledge-files",
    "/console/api/workflow-resources/files",
}
ID = "00000000-0000-7000-8000-000000000001"


@pytest.fixture(scope="module")
def client() -> TestClient:
    settings = HarnessSettings(HARNESS_SECRET_KEY="test-secret-key-that-is-long-enough-0001", _env_file=None)
    return TestClient(create_app(settings), raise_server_exceptions=False)


def status_for(client: TestClient, path: str, size: int, method: str = "POST") -> int:
    """Only states the size: a refused body is never sent."""
    kind = "multipart/form-data; boundary=b" if path in UPLOADS else "application/json"
    url = path.format_map(dict.fromkeys(("kb_id",), ID))
    headers = {"Content-Type": kind, "Content-Length": str(size)}
    # Not JSON and not a form, so a body within the limit is refused before anything else is asked.
    return client.request(method, url, content=b"{", headers=headers).status_code


@pytest.mark.parametrize(
    ("path", "limit"),
    [
        ("/widget/api/session", MB),
        ("/widget/api/session/anonymous", MB),
        ("/console/api/login", MB),
        ("/console/api/apps", MB),
        ("/v1/workflows/report/runs", 17 * MB),
        ("/console/api/workflows", 17 * MB),
        (f"/console/api/workflows/{ID}/test-run", 17 * MB),
        ("/console/api/workflow-resources/import", 17 * MB),
        ("/console/api/tool-imports", 3 * MB),
        *((path, 105 * MB) for path in sorted(UPLOADS)),
    ],
)
def test_a_body_past_the_limit_of_its_route_is_refused(client: TestClient, path: str, limit: int) -> None:
    assert status_for(client, path, limit + 1) == 413
    assert status_for(client, path, limit) in {400, 422}


@pytest.mark.parametrize(("path", "limit"), [("/hooks/workflows/token", 17 * MB), ("/v1/mcp", 17 * MB), ("/x", MB)])
def test_routes_that_read_the_body_themselves_and_unknown_paths(client: TestClient, path: str, limit: int) -> None:
    assert status_for(client, path, limit + 1) == 413


def test_a_body_without_a_stated_length_is_counted(client: TestClient) -> None:
    sent = []

    def body() -> Iterator[bytes]:
        for _ in range(8):
            sent.append(1)
            yield b" " * (MB // 4)

    answer = client.post("/widget/api/session", content=body(), headers={"Content-Type": "application/json"})

    assert answer.status_code == 413


def test_every_route_that_takes_a_file_is_known_here(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    takes_a_file = {
        path
        for path, methods in schema["paths"].items()
        for operation in methods.values()
        if "multipart/form-data" in operation.get("requestBody", {}).get("content", {})
    }

    assert takes_a_file == UPLOADS
