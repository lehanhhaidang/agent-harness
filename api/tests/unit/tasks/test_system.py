import pytest

from adapters.queue.celery_run_queue import CHAT_RESUME_TASK, CHAT_RUN_TASK
from configs import HarnessSettings
from extensions.celery_setup import build_celery, init_task_services
from tasks.system import ping


def test_ping_reports_health_from_worker_services(settings: HarnessSettings) -> None:
    init_task_services(settings)

    assert ping() == "ok"


def test_ping_fails_loudly_without_worker_services(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("extensions.celery_setup._ServiceHolder.services", None)

    with pytest.raises(RuntimeError, match="not initialized"):
        ping()


def test_beat_sends_only_tasks_the_workers_know(settings: HarnessSettings) -> None:
    celery = build_celery(settings)
    celery.loader.import_default_modules()

    assert {entry["task"] for entry in celery.conf.beat_schedule.values()} <= set(celery.tasks)
    assert {CHAT_RUN_TASK, CHAT_RESUME_TASK} <= set(celery.tasks)
