"""Cleaning up around a deleted app (spec W-delete-agent, section 4)."""

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest

from enums.accounts import WorkspaceRole
from enums.apps import AppUseKind
from libs.caller import AccountId, AdminCaller, AppId, WorkspaceId
from services.apps.deletion import AppDeletionService, AppInUseError, AppUse, RemovedApp, UnfinishedRun
from services.chat.contracts import ConversationId, RunId
from services.files.contracts import FileKey
from tests.fakes.accounts import FIXED_NOW
from tests.fakes.chat import InMemoryEvents, MemoryStopFlags

CALLER = AdminCaller(AccountId(uuid4()), WorkspaceId(uuid4()), WorkspaceRole.ADMIN)
APP = AppId(uuid4())


@dataclass
class World:
    """Every port of the service, recording what it was asked."""

    removed: RemovedApp = RemovedApp((), ())
    used_by: tuple[AppUse, ...] = ()
    broken: bool = False
    channels: list[Any] = field(default_factory=list)
    disconnected: list[Any] = field(default_factory=list)
    files: list[FileKey] = field(default_factory=list)
    woken: list[UUID] = field(default_factory=list)
    flags: MemoryStopFlags = field(default_factory=MemoryStopFlags)
    events: InMemoryEvents = field(default_factory=InMemoryEvents)

    def service(self) -> AppDeletionService:
        def remove(*_: object) -> RemovedApp:
            if self.used_by:
                raise AppInUseError(self.used_by)
            return self.removed

        def disconnect(_: object, deployment: Any) -> None:
            if self.broken:
                raise RuntimeError("Telegram is unreachable")
            self.disconnected.append(deployment)

        ports: dict[str, Any] = {
            "store": SimpleNamespace(delete=remove),
            "deployments": SimpleNamespace(list_by_app=lambda *_: self.channels),
            "channels": SimpleNamespace(disconnect=disconnect),
            "files": SimpleNamespace(delete=self.files.extend),
        }
        return AppDeletionService(
            **ports, stop_flags=self.flags, events=self.events, run_ended=self.woken.append, clock=lambda: FIXED_NOW
        )


def unfinished(*, waiting: bool) -> UnfinishedRun:
    return UnfinishedRun(RunId(uuid4()), ConversationId(uuid4()), waiting)


def test_running_runs_are_told_to_stop_and_waiting_ones_end() -> None:
    running, waiting = unfinished(waiting=False), unfinished(waiting=True)
    world = World(RemovedApp((running, waiting), ()))

    world.service().delete(CALLER, APP)

    assert world.flags.is_stop_requested(running.id)
    assert (world.events.types(running.id), world.events.types(waiting.id)) == ([], ["stopped"])
    assert world.woken == [waiting.id]


def test_a_cleanup_that_fails_does_not_stop_the_others(caplog: pytest.LogCaptureFixture) -> None:
    world = World(RemovedApp((), (FileKey("files/a.pdf"),)), broken=True, channels=["telegram"])

    world.service().delete(CALLER, APP)

    assert world.files == ["files/a.pdf"]
    assert "disconnecting a channel failed" in caplog.text


def test_an_app_in_use_keeps_its_channels() -> None:
    use = AppUse(AppUseKind.WORKFLOW, uuid4(), "Daily report")
    world = World(used_by=(use,), channels=["telegram"])

    with pytest.raises(AppInUseError, match="Daily report"):
        world.service().delete(CALLER, APP)

    assert world.disconnected == []
