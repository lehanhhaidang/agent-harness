"""The graph sync task: one document per task, waiting while another graph is built, giving up on lasting failures."""

from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock
from uuid import UUID

import pytest

from services.knowledge_graph.contracts import GraphEngineError, SyncOutcome
from tasks import knowledge_graph as graph_task
from tasks.knowledge_graph import BUSY_RETRY_SECONDS, MAX_FAILURE_RETRIES, sync_graph

WS, KB = str(UUID(int=1)), str(UUID(int=2))


class _RetryRaisedError(Exception):
    pass


@pytest.fixture
def graphs(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    service = MagicMock()
    monkeypatch.setattr(graph_task, "task_services", lambda: SimpleNamespace(knowledge_graphs=service))
    return service


@pytest.fixture
def retry(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    asked = MagicMock(side_effect=_RetryRaisedError)
    monkeypatch.setattr(sync_graph, "retry", asked)
    return asked


def run(**kwargs: int) -> str:
    return cast(Any, sync_graph).run(WS, KB, **kwargs)


@pytest.mark.parametrize(("outcome", "queued"), [(SyncOutcome.MORE, 1), (SyncOutcome.DONE, 0)])
def test_the_next_document_is_a_new_task(graphs: MagicMock, outcome: SyncOutcome, queued: int) -> None:
    graphs.sync_next.return_value = outcome

    assert run() == outcome.value
    assert graphs.queue.enqueue.call_count == queued


def test_it_waits_while_another_graph_is_built(graphs: MagicMock, retry: MagicMock) -> None:
    graphs.sync_next.return_value = SyncOutcome.BUSY

    with pytest.raises(_RetryRaisedError):
        run()
    assert retry.call_args.kwargs == {"countdown": BUSY_RETRY_SECONDS}


def test_a_storage_failure_is_retried_a_few_times(graphs: MagicMock, retry: MagicMock) -> None:
    graphs.sync_next.side_effect = GraphEngineError("down")

    with pytest.raises(_RetryRaisedError):
        run(failures=1)
    assert retry.call_args.kwargs["kwargs"] == {"failures": 2}

    with pytest.raises(GraphEngineError):
        run(failures=MAX_FAILURE_RETRIES)
