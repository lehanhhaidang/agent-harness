"""The channel runner's supervisor: which bots run, and when one that ended starts again."""

import asyncio
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

import channel_runner
from channel_runner import RESTART_MAX_SECONDS, STABLE_SECONDS, _reconcile_targets
from enums.channels import ChannelReceiveMode
from libs.caller import AppId, DeploymentId, WorkspaceId
from services.channels.contracts import ConnectionId
from services.channels.settings import ChannelDeploymentSettings, ChannelDeploymentTarget


def discord_target() -> ChannelDeploymentTarget:
    return ChannelDeploymentTarget(
        workspace_id=WorkspaceId(uuid4()),
        app_id=AppId(uuid4()),
        deployment_id=DeploymentId(uuid4()),
        connection_id=ConnectionId(uuid4()),
        channel="discord",
        name="Bot",
        enabled=True,
        history_enabled=True,
        settings=ChannelDeploymentSettings(receive_mode=ChannelReceiveMode.GATEWAY),
    )


class World:
    """Fake services around `_reconcile_targets`, with a clock and a count of gateway sign-ins."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *targets: ChannelDeploymentTarget) -> None:
        self.targets = list(targets)
        self.unreadable: set[ConnectionId] = set()
        self.token = "token"
        self.now = 0.0
        self.sign_ins: list[DeploymentId] = []
        self.running: dict[DeploymentId, Any] = {}
        self.hold = False
        self.services: Any = SimpleNamespace(
            channel_chat=SimpleNamespace(
                deployments=SimpleNamespace(list_active_runner_targets=lambda: list(self.targets))
            ),
            connections=SimpleNamespace(credentials=self.credentials),
        )
        monkeypatch.setattr(channel_runner, "_run_discord_gateway", self.gateway)

    def credentials(self, workspace_id: WorkspaceId, connection_id: ConnectionId) -> dict[str, str]:
        del workspace_id
        if connection_id in self.unreadable:
            raise ValueError("cannot decrypt")
        return {"bot_token": self.token}

    async def gateway(self, services: Any, target: ChannelDeploymentTarget, token: str, proxy: str | None) -> None:
        del services, token, proxy
        self.sign_ins.append(target.deployment_id)
        if self.hold:
            await asyncio.Event().wait()

    async def reconcile(self, after: float = 0.0) -> None:
        self.now += after
        await _reconcile_targets(self.services, self.running, None, lambda: self.now)
        await asyncio.sleep(0)


def test_unreadable_credentials_stop_only_their_own_bot(monkeypatch: pytest.MonkeyPatch) -> None:
    broken, healthy = discord_target(), discord_target()
    world = World(monkeypatch, broken, healthy)
    world.unreadable.add(broken.connection_id)

    asyncio.run(world.reconcile())

    assert world.sign_ins == [healthy.deployment_id]


def test_a_bot_that_keeps_failing_signs_in_less_and_less_often(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(monkeypatch, discord_target())

    async def one_day() -> None:
        for _ in range(24 * 60 * 4):
            await world.reconcile(after=15.0)

    asyncio.run(one_day())

    assert 24 * 3600 / RESTART_MAX_SECONDS * 0.8 < len(world.sign_ins) < 110


def test_a_new_token_starts_the_bot_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(monkeypatch, discord_target())

    async def scenario() -> None:
        await world.reconcile()
        await world.reconcile(after=1.0)
        assert len(world.sign_ins) == 1
        world.token = "replaced"
        await world.reconcile(after=1.0)

    asyncio.run(scenario())

    assert len(world.sign_ins) == 2


def test_a_bot_that_ran_for_a_while_restarts_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(monkeypatch, discord_target())
    world.hold = True

    async def scenario() -> None:
        await world.reconcile()
        [entry] = world.running.values()
        entry.task.cancel()
        await asyncio.sleep(0)
        await world.reconcile(after=STABLE_SECONDS)
        for current in world.running.values():
            current.task.cancel()

    asyncio.run(scenario())

    assert len(world.sign_ins) == 2
