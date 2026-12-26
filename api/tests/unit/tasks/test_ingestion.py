"""Ingestion Celery task retries: BUSY and transient provider errors (429 / 5xx)."""

from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock
from uuid import UUID

import pytest

from services.ingestion.indexing import IndexOutcome
from tasks import ingestion as ingestion_task
from tasks.ingestion import TRANSIENT_RETRY_MAX, index_document, transient_retry_countdown

WS, KB, DOC = str(UUID(int=1)), str(UUID(int=2)), str(UUID(int=3))


class _RetryRaisedError(Exception):
    def __init__(self, countdown: int, task_args: tuple[str, ...] | None, task_kwargs: dict[str, int] | None) -> None:
        super().__init__("retry")
        self.countdown = countdown
        self.task_args = task_args
        self.task_kwargs = task_kwargs


def test_transient_retry_countdown_caps_at_five_minutes() -> None:
    assert [transient_retry_countdown(i) for i in range(5)] == [60, 120, 240, 300, 300]


def test_retry_outcome_schedules_celery_retry_with_incremented_counter(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[bool] = []

    class FakeIndexing:
        def index(self, ws, kb, doc, *, allow_transient_retry: bool = False) -> IndexOutcome:
            del ws, kb, doc
            calls.append(allow_transient_retry)
            return IndexOutcome.RETRY

    monkeypatch.setattr(ingestion_task, "task_services", lambda: SimpleNamespace(indexing=FakeIndexing()))

    def fake_retry(*, countdown: int, args=None, kwargs=None):
        raise _RetryRaisedError(countdown, args, kwargs)

    monkeypatch.setattr(index_document, "retry", fake_retry)

    with pytest.raises(_RetryRaisedError) as exc:
        cast(Any, index_document).run(WS, KB, DOC, transient_retries=1)

    assert calls == [True]
    assert exc.value.countdown == 120
    assert exc.value.task_args == (WS, KB, DOC)
    assert exc.value.task_kwargs == {"transient_retries": 2}


def test_final_transient_attempt_disallows_further_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[bool] = []

    class FakeIndexing:
        def index(self, ws, kb, doc, *, allow_transient_retry: bool = False) -> IndexOutcome:
            del ws, kb, doc
            calls.append(allow_transient_retry)
            return IndexOutcome.FAILED

    monkeypatch.setattr(ingestion_task, "task_services", lambda: SimpleNamespace(indexing=FakeIndexing()))
    retry_mock = MagicMock()
    monkeypatch.setattr(index_document, "retry", retry_mock)

    outcome = cast(Any, index_document).run(WS, KB, DOC, transient_retries=TRANSIENT_RETRY_MAX)

    assert outcome == IndexOutcome.FAILED.value
    assert calls == [False]
    retry_mock.assert_not_called()


@pytest.mark.parametrize(
    ("redelivered", "may_go_on", "steps", "outcome"),
    [
        (False, True, ["index"], "indexed"),
        (True, True, ["take over", "index"], "indexed"),
        (True, False, ["take over"], "failed"),
    ],
)
def test_a_task_whose_worker_died_takes_over(
    redelivered: bool, may_go_on: bool, steps: list[str], outcome: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    done: list[str] = []

    class FakeIndexing:
        def take_over(self, *_ids: object) -> bool:
            done.append("take over")
            return may_go_on

        def index(self, *_ids: object, **_options: object) -> IndexOutcome:
            done.append("index")
            return IndexOutcome.INDEXED

    services = SimpleNamespace(indexing=FakeIndexing(), knowledge_graphs=MagicMock())
    monkeypatch.setattr(ingestion_task, "task_services", lambda: services)
    task = cast(Any, index_document)
    task.push_request(delivery_info={"redelivered": redelivered})
    try:
        assert task.run(WS, KB, DOC) == outcome
    finally:
        task.pop_request()

    assert done == steps
