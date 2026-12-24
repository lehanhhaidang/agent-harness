"""Holds the connections of workflows that listen to a stream of events (spec W11-07). Part of the process that holds
the bots' connections (`channel_runner`), of which there is one per installation."""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import replace

from enums.workflows import ListenerStatus
from services.workflows.contracts import WorkflowId
from services.workflows.listeners import (
    EventConnection,
    Listener,
    ListenerState,
    StreamFailedError,
    WorkflowListeners,
)

logger = logging.getLogger(__name__)

RETRY_SECONDS = 3.0
LEAST_RETRY_SECONDS = 1.0
MAX_PASSING_SECONDS = 60.0
MAX_LASTING_SECONDS = 900.0

type Sleep = Callable[[float], Awaitable[None]]


def retry_delay(asked: float | None, failures: int, *, lasting: bool) -> float:
    """How long to wait: what the server asked for, doubled with each failure in a row."""
    most = MAX_LASTING_SECONDS if lasting else MAX_PASSING_SECONDS
    base = min(max(asked if asked is not None else RETRY_SECONDS, LEAST_RETRY_SECONDS), most)
    return min(base * 2 ** min(failures, 20), most)


class _Listening:
    """One listener's connection, made again whenever it ends."""

    def __init__(self, listeners: WorkflowListeners, listener: Listener, sleep: Sleep) -> None:
        self._listeners, self._listener, self._sleep = listeners, listener, sleep
        self.state = ListenerState(ListenerStatus.CONNECTING, listeners.clock())
        self._last_id = ""
        self._asked: float | None = None

    async def run(self) -> None:
        failures = 0
        while True:
            await self.show()
            lasting = False
            try:
                auth = await asyncio.to_thread(self._listeners.auth, self._listener)
                async with self._listeners.source.connect(self._listener.url, auth, self._last_id) as connection:
                    failures = 0
                    await self._become(ListenerStatus.CONNECTED)
                    await self._listen(connection)
                await self._become(ListenerStatus.RETRYING, "stream_ended")
            except StreamFailedError as error:
                lasting = error.lasting
                await self._become(ListenerStatus.RETRYING, error.code, error.detail)
            except Exception:
                logger.exception("Listening for workflow %s failed", self._listener.workflow_id)
                await self._become(ListenerStatus.RETRYING, "connection_failed")
            await self._sleep(retry_delay(self._asked, failures, lasting=lasting))
            failures += 1

    async def _listen(self, connection: EventConnection) -> None:
        try:
            async for event in connection.events():
                # Like a browser's `onmessage`: events with a name of their own are for someone else.
                if event.name == "message" and not await self._start(event.data):
                    self.state = replace(self.state, skipped=self.state.skipped + 1)
        finally:
            self._last_id, self._asked = connection.last_id, connection.retry_seconds or self._asked

    async def _start(self, data: str) -> bool:
        try:
            return await asyncio.to_thread(self._listeners.receive, self._listener, data) is not None
        except Exception:
            logger.exception("An event of workflow %s started nothing", self._listener.workflow_id)
            return False

    async def _become(self, status: ListenerStatus, code: str | None = None, detail: str | None = None) -> None:
        since = self.state.since if status is self.state.status else self._listeners.clock()
        self.state = replace(self.state, status=status, since=since, code=code, detail=detail)
        await self.show()

    async def show(self) -> None:
        """A state that cannot be stored must not end the listening."""
        with contextlib.suppress(Exception):
            await asyncio.to_thread(self._listeners.states.put, self._listener.workflow_id, self.state)


class EventListener:
    def __init__(self, listeners: WorkflowListeners, sleep: Sleep = asyncio.sleep) -> None:
        self._listeners, self._sleep = listeners, sleep
        self._running: dict[WorkflowId, tuple[Listener, _Listening, asyncio.Task[None]]] = {}

    async def reconcile(self) -> None:
        """Connect what should listen now and end the rest. A failure here leaves the connections as they are."""
        try:
            wanted = {each.workflow_id: each for each in await asyncio.to_thread(self._listeners.wanted)}
        except Exception:
            logger.exception("Cannot read which workflows listen")
            wanted = {workflow_id: listener for workflow_id, (listener, _, _) in self._running.items()}
        for workflow_id, (listener, _, task) in list(self._running.items()):
            if wanted.get(workflow_id) != listener or task.done():
                await self._end(workflow_id)
        for workflow_id, listener in wanted.items():
            if workflow_id in self._running:
                await self._running[workflow_id][1].show()
                continue
            listening = _Listening(self._listeners, listener, self._sleep)
            task = asyncio.create_task(listening.run(), name=f"events-{workflow_id}")
            self._running[workflow_id] = (listener, listening, task)

    async def _end(self, workflow_id: WorkflowId) -> None:
        _, _, task = self._running.pop(workflow_id)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
        with contextlib.suppress(Exception):
            await asyncio.to_thread(self._listeners.states.forget, workflow_id)

    async def close(self) -> None:
        for workflow_id in list(self._running):
            await self._end(workflow_id)
