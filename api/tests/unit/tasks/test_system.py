import pytest

from configs import HarnessSettings
from extensions.celery_setup import init_task_services
from tasks.system import ping


def test_ping_reports_health_from_worker_services(settings: HarnessSettings) -> None:
    init_task_services(settings)

    assert ping() == "ok"


def test_ping_fails_loudly_without_worker_services(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("extensions.celery_setup._ServiceHolder.services", None)

    with pytest.raises(RuntimeError, match="not initialized"):
        ping()
