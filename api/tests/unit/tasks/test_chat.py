"""Chat tasks also send the reply of runs that came from a channel (spec P4-14)."""

from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

import pytest

from tasks import chat as chat_tasks

RUN = UUID(int=5)


@pytest.fixture
def services(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    fake = SimpleNamespace(chat_runs=MagicMock(), channel_chat=MagicMock(), workflow_chats=MagicMock())
    fake.workflow_chats.take.return_value = False
    monkeypatch.setattr(chat_tasks, "task_services", lambda: fake)
    return fake


def test_a_finished_run_replies_in_its_channel(services: SimpleNamespace) -> None:
    chat_tasks.run_chat(str(RUN))

    services.chat_runs.execute.assert_called_once_with(RUN)
    services.channel_chat.deliver.assert_called_once_with(RUN)


def test_a_message_to_a_workflow_is_not_answered_by_a_model(services: SimpleNamespace) -> None:
    services.workflow_chats.take.return_value = True

    chat_tasks.run_chat(str(RUN))

    services.workflow_chats.take.assert_called_once_with(RUN)
    services.chat_runs.execute.assert_not_called()


def test_a_crashed_run_still_replies_after_its_error_event(services: SimpleNamespace) -> None:
    services.chat_runs.execute.side_effect = RuntimeError("boom")
    services.channel_chat.deliver.side_effect = lambda _: services.chat_runs.fail_unexpectedly.assert_called_once()

    with pytest.raises(RuntimeError):
        chat_tasks.run_chat(str(RUN))

    services.channel_chat.deliver.assert_called_once_with(RUN)


def test_a_resumed_run_that_crashes_still_replies(services: SimpleNamespace) -> None:
    services.chat_runs.resume.side_effect = RuntimeError("boom")

    with pytest.raises(RuntimeError):
        chat_tasks.resume_chat(str(RUN))

    services.channel_chat.deliver.assert_called_once_with(RUN)


def test_a_failed_reply_does_not_fail_the_run(services: SimpleNamespace) -> None:
    services.channel_chat.deliver.side_effect = RuntimeError("Discord is down")

    chat_tasks.run_chat(str(RUN))

    services.chat_runs.fail_unexpectedly.assert_not_called()
