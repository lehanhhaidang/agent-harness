from fastapi.testclient import TestClient

from app import create_app
from configs import DawkeepSettings


def test_health_endpoint_reports_ok(settings: DawkeepSettings) -> None:
    client = TestClient(create_app(settings))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"name": "dawkeep", "version": "0.1.0", "status": "ok"}
