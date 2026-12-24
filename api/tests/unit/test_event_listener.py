"""The connections of workflows that listen to a stream of events (spec W11-07)."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest

from enums.workflows import ListenerStatus
from event_listener import EventListener, retry_delay
from libs.caller import WorkspaceId
from libs.sse import ServerEvent
from services.workflows.contracts import WorkflowId
from services.workflows.listeners import Listener, ListenerState, StreamFailedError

NOW = datetime(2026, 12, 24, tzinfo=UTC)
LISTENER = Listener(WorkspaceId(uuid4()), WorkflowId(uuid4()), 1, "https://a.vn/events")


@dataclass
class Connection:
    plan: list[Any]
    last_id: str = ""
    retry_seconds: float | None = None

    async def events(self) -> AsyncIterator[ServerEvent]:
        for step in self.plan:
            if step == "hold":
                await asyncio.Event().wait()
            elif isinstance(step, Exception):
                raise step
            else:
                self.last_id = "9"
                yield step


@dataclass
class Listeners:
    """Each connection follows the next plan; the last one holds."""

    plans: list[Any]
    listeners: list[Listener] = field(default_factory=lambda: [LISTENER])
    asked_ids: list[str] = field(default_factory=list)
    received: list[str] = field(default_factory=list)
    kept: dict[WorkflowId, ListenerState] = field(default_factory=dict)
    closed: int = 0

    @property
    def source(self) -> "Listeners":
        return self

    @property
    def states(self) -> "Listeners":
        return self

    def clock(self) -> datetime:
        return NOW

    def wanted(self) -> list[Listener]:
        return self.listeners

    def auth(self, listener: Listener) -> None:
        del listener

    def receive(self, listener: Listener, data: str) -> str | None:
        del listener
        if data == "boom":
            raise RuntimeError
        self.received.append(data)
        return None if data == "bad" else "run"

    def put(self, workflow_id: WorkflowId, state: ListenerState) -> None:
        self.kept[workflow_id] = state

    def forget(self, workflow_id: WorkflowId) -> None:
        self.kept.pop(workflow_id, None)

    @asynccontextmanager
    async def connect(self, url: str, auth: Any, last_id: str) -> AsyncGenerator[Connection]:
        del url, auth
        self.asked_ids.append(last_id)
        plan = self.plans.pop(0) if self.plans else ["hold"]
        if isinstance(plan, Exception):
            raise plan
        try:
            yield plan if isinstance(plan, Connection) else Connection(plan, last_id)
        finally:
            self.closed += 1


async def _until(condition: Any) -> None:
    async with asyncio.timeout(5):
        while not condition():
            await asyncio.sleep(0.005)


def play(listeners: Any, condition: Any, then: Any = None) -> list[float]:
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    async def main() -> None:
        listener = EventListener(listeners, sleep)
        try:
            await listener.reconcile()
            await _until(condition)
            if then is not None:
                await then(listener)
        finally:
            await listener.close()

    asyncio.run(main())
    return slept


def test_events_start_runs_and_named_ones_do_not() -> None:
    plan = [ServerEvent(data) for data in ("a", "bad", "boom")] + [ServerEvent("x", "tick"), ServerEvent("b"), "hold"]
    listeners = Listeners([plan])
    states: list[ListenerState] = []

    async def look(listener: EventListener) -> None:
        await listener.reconcile()
        states.append(listeners.kept[LISTENER.workflow_id])

    play(listeners, lambda: "b" in listeners.received, look)
    assert listeners.received == ["a", "bad", "b"]
    assert (states[0].status, states[0].skipped, states[0].since) == (ListenerStatus.CONNECTED, 2, NOW)
    assert (listeners.kept, listeners.closed) == ({}, 1)


def test_it_connects_again_where_it_stopped() -> None:
    first = Connection([ServerEvent("a"), StreamFailedError("connection_failed")], retry_seconds=1.5)
    refused = StreamFailedError("stream_refused", "HTTP 404", lasting=True)
    listeners = Listeners([first, refused, StreamFailedError("connection_failed"), []])
    slept = play(listeners, lambda: len(listeners.asked_ids) == 5)
    assert listeners.asked_ids == ["", "9", "9", "9", "9"]
    assert slept == [1.5, 3.0, 6.0, 1.5]


def test_a_state_says_why_it_is_not_connected() -> None:
    listeners = Listeners([StreamFailedError("stream_refused", "HTTP 404", lasting=True)])
    seen: list[ListenerState] = []
    keep = listeners.put
    listeners.put = lambda workflow_id, state: (seen.append(state), keep(workflow_id, state))[1]  # type: ignore[method-assign]
    play(listeners, lambda: len(seen) >= 3)
    assert [(state.status, state.code, state.detail) for state in seen[:2]] == [
        (ListenerStatus.CONNECTING, None, None),
        (ListenerStatus.RETRYING, "stream_refused", "HTTP 404"),
    ]


def test_a_new_version_replaces_the_connection_and_an_equal_one_keeps_it() -> None:
    listeners = Listeners([])

    async def change(listener: EventListener) -> None:
        await listener.reconcile()
        assert len(listeners.asked_ids) == 1
        listeners.listeners = [replace(LISTENER, version=2)]
        await listener.reconcile()
        await _until(lambda: len(listeners.asked_ids) == 2)
        assert listeners.closed == 1
        listeners.listeners = []
        await listener.reconcile()
        assert (listeners.closed, listeners.kept) == (2, {})

    play(listeners, lambda: listeners.asked_ids, change)


def test_a_database_that_is_away_ends_no_connection() -> None:
    listeners = Listeners([])

    async def fail(listener: EventListener) -> None:
        def broken() -> list[Listener]:
            raise OSError

        listeners.wanted = broken  # type: ignore[method-assign]
        await listener.reconcile()
        assert (listeners.closed, len(listeners.asked_ids)) == (0, 1)

    play(listeners, lambda: listeners.asked_ids, fail)


@pytest.mark.parametrize(
    ("asked", "failures", "lasting", "seconds"),
    [(None, 0, False, 3), (None, 9, False, 60), (None, 99, True, 900), (0, 0, False, 1), (9999, 0, False, 60)],
)
def test_the_wait_before_the_next_try(asked: float | None, failures: int, lasting: bool, seconds: float) -> None:
    assert retry_delay(asked, failures, lasting=lasting) == seconds
