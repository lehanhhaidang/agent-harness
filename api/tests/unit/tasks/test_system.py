import pytest

from adapters.queue.names import (
    TASK_APPROVALS_EXPIRE,
    TASK_CHANNEL_DELIVER_RUN,
    TASK_CHANNEL_HANDLE_BUTTON,
    TASK_CHANNEL_HANDLE_MESSAGE,
    TASK_CHAT_COMPACT,
    TASK_CHAT_RESUME,
    TASK_CHAT_RUN,
    TASK_INDEX_DOCUMENT,
    TASK_WORKFLOW_ADVANCE,
    TASK_WORKFLOW_TICK,
)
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
    expected_tasks = {
        TASK_CHAT_RUN,
        TASK_CHAT_RESUME,
        TASK_CHAT_COMPACT,
        TASK_INDEX_DOCUMENT,
        TASK_APPROVALS_EXPIRE,
        TASK_WORKFLOW_ADVANCE,
        TASK_WORKFLOW_TICK,
        TASK_CHANNEL_HANDLE_MESSAGE,
        TASK_CHANNEL_HANDLE_BUTTON,
        TASK_CHANNEL_DELIVER_RUN,
    }
    assert expected_tasks <= set(celery.tasks)
