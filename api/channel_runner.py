"""Background runner for polling (Telegram) and Gateway WebSocket (Discord) channel deployments (spec P4-12), and for
the streams of events that workflows listen to (`event_listener`).

Start one instance per installation (`MODE=channels`):
    uv run python -m channel_runner
"""

import asyncio
import contextlib
import hashlib
import logging
import re
import signal
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

import discord

from adapters.redis_keys import CHANNELS_RELOAD_CHANNEL
from configs import DawkeepSettings
from enums.channels import (
    ChannelConnectionState,
    ChannelName,
    ChannelReceiveMode,
    ChannelSendErrorKind,
    ConnectionStatus,
)
from event_listener import EventListener
from extensions.application_services import ApplicationServices, build_application_services
from extensions.logging_setup import configure_logging
from libs.caller import DeploymentId
from services.channels.contracts import (
    BUTTON_CALLBACK_PREFIX,
    MENU_CALLBACK_PREFIX,
    QUESTION_CALLBACK_PREFIX,
    ChannelSendError,
    ConnectionChange,
    InboundButtonPress,
    InboundMessage,
)
from services.channels.settings import ChannelDeploymentTarget

logger = logging.getLogger(__name__)

RECONCILE_SECONDS = 15.0
POLL_TIMEOUT_SECONDS = 25
RETRY_BACKOFF_SECONDS = 5.0
RESTART_BASE_SECONDS = 15.0
RESTART_MAX_SECONDS = 900.0
"""A bot that keeps failing signs in at most this rarely: Discord resets a token after 1,000 sign-ins a day."""
STABLE_SECONDS = 300.0
"""A bot that ran this long before it ended starts over with the shortest restart delay."""
INTENTS_HINT = "Enable Message Content Intent in the Discord Developer Portal (Bot tab)."
DISCORD_REVOKED = "Discord rejected this bot token. Paste a new one on Connections."


def _target_signature(target: ChannelDeploymentTarget, token: str) -> str:
    token_hash = hashlib.sha256(token.encode()).hexdigest()[:16]
    return f"{target.channel}:{target.connection_id}:{target.settings.receive_mode.value}:{token_hash}"


def _strip_bot_mention(content: str, bot_id: int) -> str:
    return re.sub(rf"<@!?{bot_id}>\s*", "", content).strip()


async def _set_state(
    services: ApplicationServices,
    target: ChannelDeploymentTarget,
    state: ChannelConnectionState,
    error: str | None = None,
) -> None:
    await asyncio.to_thread(
        services.channel_chat.deployments.set_connection_state,
        target.workspace_id,
        target.deployment_id,
        state,
        error,
    )


async def _mark_connection_broken(services: ApplicationServices, target: ChannelDeploymentTarget, reason: str) -> None:
    await _set_state(services, target, ChannelConnectionState.ERROR, reason)
    await asyncio.to_thread(
        services.connections.store.update,
        target.workspace_id,
        target.connection_id,
        ConnectionChange(status=ConnectionStatus.NEEDS_ATTENTION, last_error=reason),
    )


async def _dispatch_telegram_updates(
    services: ApplicationServices, target: ChannelDeploymentTarget, updates: list[dict[str, Any]]
) -> int | None:
    plugin = services.connections.plugin("telegram")
    queue = services.channel_chat.inbound_queue
    assert queue is not None
    next_offset: int | None = None
    for update in updates:
        if "update_id" in update:
            next_offset = int(update["update_id"]) + 1
        parsed = plugin.parse_update(update)
        if isinstance(parsed, InboundButtonPress):
            await asyncio.to_thread(queue.enqueue_button, target.deployment_id, parsed)
        elif isinstance(parsed, InboundMessage):
            await asyncio.to_thread(queue.enqueue_message, target.deployment_id, parsed)
    return next_offset


async def _run_telegram_polling(services: ApplicationServices, target: ChannelDeploymentTarget, token: str) -> None:
    plugin = services.connections.plugin("telegram")
    creds = {"bot_token": token}
    offset: int | None = None
    connected = False
    while True:
        try:
            updates = await asyncio.to_thread(plugin.poll_updates, creds, offset=offset, timeout=POLL_TIMEOUT_SECONDS)
            if not connected:
                await _set_state(services, target, ChannelConnectionState.CONNECTED)
                connected = True
            next_offset = await _dispatch_telegram_updates(services, target, updates)
            if next_offset is not None:
                offset = next_offset
        except asyncio.CancelledError:
            raise
        except ChannelSendError as error:
            connected = False
            if error.kind == ChannelSendErrorKind.CREDENTIALS:
                await _mark_connection_broken(services, target, error.message)
                return
            await _set_state(services, target, ChannelConnectionState.ERROR, error.message)
            await asyncio.sleep(error.retry_after_seconds or RETRY_BACKOFF_SECONDS)
        except Exception:
            logger.exception("Telegram polling error on deployment %s", target.deployment_id)
            connected = False
            await asyncio.sleep(RETRY_BACKOFF_SECONDS)


def _discord_message_event(message: discord.Message, bot_user: discord.ClientUser) -> InboundMessage:
    is_dm = isinstance(message.channel, discord.DMChannel)
    chat_kind: Literal["private", "group", "channel"] = "private" if is_dm else "channel"
    mentioned = (
        any(u.id == bot_user.id for u in message.mentions)
        or f"<@{bot_user.id}>" in message.content
        or f"<@!{bot_user.id}>" in message.content
    )
    raw = _strip_bot_mention(message.content, bot_user.id) if (not is_dm and mentioned) else message.content.strip()
    channel_name = getattr(message.channel, "name", None)
    guild_name = message.guild.name if message.guild else None
    chat_title = f"{guild_name} / #{channel_name}" if guild_name and channel_name else message.author.display_name
    return InboundMessage(
        update_id=str(message.id),
        chat_id=str(message.channel.id),
        chat_kind=chat_kind,
        chat_title=chat_title,
        sender_id=str(message.author.id),
        sender_name=message.author.display_name,
        sender_username=message.author.name,
        text=raw or None,
        is_mention=mentioned,
    )


BUTTON_PREFIXES = (BUTTON_CALLBACK_PREFIX, QUESTION_CALLBACK_PREFIX, MENU_CALLBACK_PREFIX)


def _discord_button_event(interaction: discord.Interaction) -> InboundButtonPress | None:
    data = interaction.data
    if not isinstance(data, dict):
        return None
    custom_id = data.get("custom_id")
    if not isinstance(custom_id, str) or not custom_id.startswith(BUTTON_PREFIXES):
        return None
    if interaction.channel_id is None or interaction.message is None or interaction.user is None:
        return None
    return InboundButtonPress(
        update_id=str(interaction.id),
        chat_id=str(interaction.channel_id),
        message_id=str(interaction.message.id),
        sender_id=str(interaction.user.id),
        sender_name=interaction.user.display_name,
        sender_username=interaction.user.name,
        callback_data=custom_id,
        chat_kind="private" if interaction.guild_id is None else "channel",
    )


def _build_discord_client(
    services: ApplicationServices, target: ChannelDeploymentTarget, proxy: str | None
) -> discord.Client:
    queue = services.channel_chat.inbound_queue
    assert queue is not None
    intents = discord.Intents.default()
    intents.message_content = True

    class DawkeepDiscordClient(discord.Client):
        async def on_ready(self) -> None:
            logger.info("Discord gateway ready for deployment %s", target.deployment_id)
            await _set_state(services, target, ChannelConnectionState.CONNECTED)

        async def on_message(self, message: discord.Message) -> None:
            if self.user is None or message.author.bot or message.author.id == self.user.id:
                return
            await asyncio.to_thread(
                queue.enqueue_message, target.deployment_id, _discord_message_event(message, self.user)
            )

        async def on_interaction(self, interaction: discord.Interaction) -> None:
            if interaction.type is not discord.InteractionType.component:
                return
            press = _discord_button_event(interaction)
            if press is None:
                return
            with contextlib.suppress(discord.HTTPException):
                await interaction.response.defer()
            await asyncio.to_thread(queue.enqueue_button, target.deployment_id, press)

    return DawkeepDiscordClient(intents=intents, proxy=proxy)


async def _run_discord_gateway(
    services: ApplicationServices, target: ChannelDeploymentTarget, token: str, proxy: str | None
) -> None:
    client = _build_discord_client(services, target, proxy)
    try:
        async with client:
            await client.start(token, reconnect=True)
    except asyncio.CancelledError:
        await client.close()
        raise
    except discord.LoginFailure:
        await _mark_connection_broken(services, target, DISCORD_REVOKED)
    except discord.PrivilegedIntentsRequired:
        await _set_state(services, target, ChannelConnectionState.ERROR, INTENTS_HINT)
    except Exception:
        logger.exception("Discord gateway failed for deployment %s", target.deployment_id)
        await _set_state(services, target, ChannelConnectionState.ERROR, "Discord Gateway disconnected unexpectedly.")


@dataclass
class _Running:
    """One bot's task, kept after it ends so that its restart can wait."""

    signature: str
    task: asyncio.Task[None]
    started: float
    failures: int = 0
    """Short-lived attempts in a row before this one."""
    ended: float | None = None

    def restart_due(self, now: float) -> bool:
        if not self.task.done():
            return False
        if self.ended is None:
            self.ended = now
        if self._stable:
            return True
        delay = min(RESTART_BASE_SECONDS * 2 ** min(self.failures, 10), RESTART_MAX_SECONDS)
        return now - self.ended >= delay

    @property
    def next_failures(self) -> int:
        return 0 if self._stable else self.failures + 1

    @property
    def _stable(self) -> bool:
        return self.ended is not None and self.ended - self.started >= STABLE_SECONDS


async def _desired_targets(
    services: ApplicationServices,
) -> dict[DeploymentId, tuple[ChannelDeploymentTarget, str, str]]:
    """Bots that should run. One with unreadable credentials is skipped, so it cannot stop the others."""
    targets = await asyncio.to_thread(services.channel_chat.deployments.list_active_runner_targets)
    desired: dict[DeploymentId, tuple[ChannelDeploymentTarget, str, str]] = {}
    for target in targets:
        try:
            creds = await asyncio.to_thread(services.connections.credentials, target.workspace_id, target.connection_id)
        except Exception:
            logger.exception("Cannot read the credentials of deployment %s; skipping it", target.deployment_id)
            continue
        token = creds.get("bot_token", "").strip()
        if token:
            desired[target.deployment_id] = (target, token, _target_signature(target, token))
    return desired


async def _reconcile_targets(
    services: ApplicationServices,
    running: dict[DeploymentId, _Running],
    proxy: str | None,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    desired = await _desired_targets(services)
    for dep_id in list(running):
        entry = running[dep_id]
        want = desired.get(dep_id)
        if want is None or want[2] != entry.signature:
            entry.task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await entry.task
            del running[dep_id]

    now = clock()
    for dep_id, (target, token, sig) in desired.items():
        previous = running.get(dep_id)
        if previous is not None and not previous.restart_due(now):
            continue
        coro = _runner_coro(services, target, token, proxy)
        if coro is not None:
            task = asyncio.create_task(coro, name=f"channel-{target.channel}-{dep_id}")
            running[dep_id] = _Running(sig, task, now, previous.next_failures if previous else 0)


def _runner_coro(services: ApplicationServices, target: ChannelDeploymentTarget, token: str, proxy: str | None) -> Any:
    if target.channel == ChannelName.TELEGRAM and target.settings.receive_mode is ChannelReceiveMode.POLLING:
        return _run_telegram_polling(services, target, token)
    if target.channel == ChannelName.DISCORD and target.settings.receive_mode is ChannelReceiveMode.GATEWAY:
        return _run_discord_gateway(services, target, token, proxy)
    return None


async def run_supervisor(settings: DawkeepSettings) -> None:
    services = build_application_services(settings)
    running: dict[DeploymentId, _Running] = {}
    events = EventListener(services.workflow_listeners)
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop_event.set)

    pubsub = services.resources.async_redis.pubsub()
    await pubsub.subscribe(CHANNELS_RELOAD_CHANNEL)
    try:
        await _reconcile_targets(services, running, settings.OUTBOUND_PROXY_URL)
        await events.reconcile()
        while not stop_event.is_set():
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    pubsub.get_message(ignore_subscribe_messages=True, timeout=RECONCILE_SECONDS),
                    timeout=RECONCILE_SECONDS + 1,
                )
            if not stop_event.is_set():
                await _reconcile_targets(services, running, settings.OUTBOUND_PROXY_URL)
                await events.reconcile()
    finally:
        await pubsub.unsubscribe(CHANNELS_RELOAD_CHANNEL)
        await pubsub.aclose()
        await events.close()
        for entry in running.values():
            entry.task.cancel()
        for entry in running.values():
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await entry.task
        await services.resources.aclose()


def main() -> None:
    settings = DawkeepSettings()
    configure_logging(settings.LOG_LEVEL)
    logger.info("Starting channel runner")
    asyncio.run(run_supervisor(settings))


if __name__ == "__main__":
    main()
