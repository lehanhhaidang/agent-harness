"""Channel deployment lifecycle and inbound chat orchestration (specs P4-08 part C, P4-12)."""

import hmac
import logging
import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Protocol

from domain.inputs.forms import CHOSEN
from enums.approvals import InputAction, InputKind
from enums.channels import (
    ChannelConnectionState,
    ChannelName,
    ChannelReceiveMode,
    DiscordReplyScope,
)
from enums.tool_policy import ToolApprover
from libs.caller import AppId, DeploymentId, EndUserCaller, WorkspaceId
from libs.rate_limits import RateLimitedError, TooManyActiveRunsError
from services.approvals.contracts import AlreadyDecidedError, ApprovalId, ApprovalNotFoundError, NotApproverError
from services.approvals.service import ApprovalService
from services.channels.contracts import (
    BUTTON_CALLBACK_PREFIX,
    MENU_CALLBACK_PREFIX,
    PRESSED_ON,
    PRESSED_VALUE,
    QUESTION_CALLBACK_PREFIX,
    ChannelButton,
    ChannelDeploymentSettings,
    ChannelSendError,
    ChatInfo,
    ConnectionId,
    InboundButtonPress,
    InboundMessage,
    MessageEdit,
)
from services.channels.service import ConnectionService
from services.channels.settings import (
    ChannelDeploymentStore,
    ChannelDeploymentTarget,
    ChannelSeenChatStore,
    default_receive_mode,
    may_write,
)
from services.chat.contracts import ConversationId, InvalidQuestionError, RunEventStream, RunId
from services.chat.events import (
    InputRequest,
    InputRequired,
    MessageEnd,
    Retrieval,
    RetrievedSource,
    RunError,
    Stopped,
    TextDelta,
)
from services.chat.service import LATEST_CONVERSATION, ChatService
from services.deployments.contracts import (
    ChannelConnectError,
    ChannelConnectionInUseError,
    DeploymentPatch,
    DeploymentRecord,
    InvalidDeploymentSettingsError,
    PublicHttpsRequiredError,
)

logger = logging.getLogger(__name__)

MAX_BUTTON_OPTIONS = 8
MAX_BUTTON_LABEL_LENGTH = 60
MAX_WELCOME_MESSAGE_LENGTH = 1000
READ_NOW_MS = 1
"""Events already stored are read without waiting; 0 would mean waiting forever."""
UPDATE_DEDUP_SECONDS = 24 * 60 * 60
GROUP_NOTICE_SECONDS = 30 * 24 * 60 * 60
"""How long a group is remembered as already told that the bot only reads private chats."""
BUTTON_TOKEN_TTL_SECONDS = 60 * 60
PENDING_DELIVERY_TTL_SECONDS = 24 * 60 * 60

NOT_ALLOWED_REPLY = "You cannot use this bot."
PRIVATE_TEXT_ONLY_REPLY = "I can only read text messages in a private chat."
TEXT_ONLY_REPLY = "I can only read text messages."
RATE_LIMIT_REPLY = "Too many messages. Please wait a moment."
WAITING_ADMIN_REPLY = "Waiting for an admin to approve..."
NEW_CONVERSATION_REPLY = "Started a new conversation."
UNSUPPORTED_QUESTION_REPLY = "This question could not be answered here, so it was skipped."
WRONG_USER_BUTTON_REPLY = "Only the person who asked can choose."
EXPIRED_BUTTON_REPLY = "This button is no longer active."
UNEXPECTED_ERROR_REPLY = "Something went wrong. Try again."


POSTED = "posted"
"""The claim of a message sent without being asked."""


@dataclass(frozen=True, slots=True)
class ButtonActionData:
    deployment_id: DeploymentId
    run_id: RunId
    request_id: ApprovalId
    expected_sender_id: str
    action: InputAction
    option_id: str | None
    prompt_text: str
    buttons: tuple[ChannelButton, ...]


@dataclass(frozen=True, slots=True)
class _Outcome:
    """How a run ended or paused, with the answer text and sources published before that."""

    event: MessageEnd | RunError | Stopped | InputRequired
    text: str
    sources: list[RetrievedSource]
    cursor: str


@dataclass(frozen=True, slots=True)
class PendingChannelDelivery:
    workspace_id: WorkspaceId
    deployment_id: DeploymentId
    connection_id: ConnectionId
    chat_id: str
    sender_id: str
    sender_name: str
    sender_username: str | None
    read_from: str


class ChannelStateStore(Protocol):
    """Short-lived coordination state in Redis for inbound deduplication, buttons, and reload signals."""

    def mark_seen_update(self, deployment_id: DeploymentId, update_id: str, *, ttl_seconds: int) -> bool:
        """Returns True the first time `(deployment_id, update_id)` is seen, False on duplicates."""
        ...

    def store_button_action(self, token: str, data: ButtonActionData, *, ttl_seconds: int) -> None: ...

    def get_button_action(self, token: str) -> ButtonActionData | None: ...

    def store_pending_delivery(self, run_id: RunId, data: PendingChannelDelivery, *, ttl_seconds: int) -> None: ...

    def get_pending_delivery(self, run_id: RunId) -> PendingChannelDelivery | None: ...

    def claim_delivery(self, run_id: RunId, read_from: str, *, ttl_seconds: int) -> bool:
        """True for the one caller that may send what the run published after `read_from`."""
        ...

    def pop_pending_delivery(self, run_id: RunId) -> PendingChannelDelivery | None: ...

    def mark_new_conversation(self, deployment_id: DeploymentId, sender_id: str, scope: str) -> None: ...

    def consume_new_conversation(self, deployment_id: DeploymentId, sender_id: str, scope: str) -> bool: ...

    def notify_reload(self) -> None: ...


class ChannelInboundQueue(Protocol):
    def enqueue_message(self, deployment_id: DeploymentId, message: InboundMessage) -> None: ...

    def enqueue_button(self, deployment_id: DeploymentId, press: InboundButtonPress) -> None: ...

    def enqueue_deliver_run(self, run_id: RunId) -> None: ...

    def enqueue_deliver_post(self, message_id: RunId) -> None: ...


class WorkflowQuestions(Protocol):
    """What a workflow asks the person chatting (spec W10-11)."""

    def asked_on(self, deployment_id: DeploymentId, subject: str, message_id: str) -> ConversationId | None:
        """The conversation of the open question this person was asked with that message."""
        ...

    def cancel(self, deployment_id: DeploymentId, subject: str, scope: str) -> None:
        """End every open question of a person in one chat."""
        ...

    def starts_workflow(self, app_id: AppId) -> bool:
        """Whether messages to the app start a workflow."""
        ...


# ---------- deployment lifecycle hooks ----------


@dataclass(frozen=True, slots=True)
class ChannelDeploymentLifecycle:
    """Connects and disconnects Telegram webhooks and notifies the `channels` runner (specs P4-08, P4-12)."""

    connections: ConnectionService
    deployments: ChannelDeploymentStore
    state: ChannelStateStore
    public_url: str | None
    new_secret: Callable[[int], str] = secrets.token_urlsafe

    @property
    def https_public_url(self) -> str | None:
        url = (self.public_url or "").strip().rstrip("/")
        return url if url.startswith("https://") else None

    def prepare_create(
        self, workspace_id: WorkspaceId, connection_id: ConnectionId, receive_mode: ChannelReceiveMode | None
    ) -> ChannelDeploymentSettings:
        conn = self.connections.store.get(workspace_id, connection_id)
        plugin = self.connections.plugin(conn.channel)
        mode = receive_mode or default_receive_mode(conn.channel, https_public_url=self.https_public_url is not None)
        self._check_mode(conn.channel, plugin.manifest.receive_modes, mode)
        secret = self.new_secret(32) if conn.channel == "telegram" else None
        return ChannelDeploymentSettings(receive_mode=mode, webhook_secret=secret)

    def prepare_swap(
        self,
        workspace_id: WorkspaceId,
        channel: str,
        connection_id: ConnectionId,
        current: ChannelDeploymentSettings,
    ) -> ChannelDeploymentSettings:
        conn = self.connections.store.get(workspace_id, connection_id)
        if conn.channel != channel:
            raise InvalidDeploymentSettingsError(
                f"Choose a {channel} connection for this deployment (got {conn.channel})."
            )
        if self.deployments.find_by_connection(workspace_id, connection_id) is not None:
            raise ChannelConnectionInUseError
        return replace(current, connection_state=ChannelConnectionState.DISCONNECTED, connection_error=None)

    def validate_update(
        self, channel: str, current: ChannelDeploymentSettings, patch: DeploymentPatch
    ) -> ChannelDeploymentSettings:
        plugin = self.connections.plugin(channel)
        mode = patch.receive_mode if "receive_mode" in patch.fields and patch.receive_mode else current.receive_mode
        self._check_mode(channel, plugin.manifest.receive_modes, mode)
        access = (
            patch.channel_access_mode
            if "channel_access_mode" in patch.fields and patch.channel_access_mode
            else current.access_mode
        )
        allowed = (
            patch.allowed_users
            if "allowed_users" in patch.fields and patch.allowed_users is not None
            else current.allowed_users
        )
        welcome = patch.welcome_message if "welcome_message" in patch.fields else current.welcome_message
        if isinstance(welcome, str):
            welcome = welcome.strip()[:MAX_WELCOME_MESSAGE_LENGTH] or None
        scope = (
            patch.discord_scope if "discord_scope" in patch.fields and patch.discord_scope else current.discord_scope
        )
        everyone = current.mention_everyone
        if "mention_everyone" in patch.fields and patch.mention_everyone is not None:
            everyone = patch.mention_everyone
        sources = current.show_sources
        if "show_sources" in patch.fields and patch.show_sources is not None:
            sources = patch.show_sources
        secret = current.webhook_secret or (self.new_secret(32) if channel == ChannelName.TELEGRAM else None)
        return replace(
            current,
            receive_mode=mode,
            access_mode=access,
            allowed_users=tuple(allowed),
            welcome_message=welcome,
            discord_scope=scope,
            mention_everyone=everyone,
            show_sources=sources,
            webhook_secret=secret,
        )

    def sync_live(
        self,
        workspace_id: WorkspaceId,
        deployment: DeploymentRecord,
        *,
        previous_enabled: bool,
        previous_mode: ChannelReceiveMode | None,
    ) -> DeploymentRecord:
        if deployment.connection_id is None or deployment.channel is None or deployment.channel_settings is None:
            return deployment
        settings = deployment.channel_settings
        plugin = self.connections.plugin(deployment.channel)
        creds = self.connections.credentials(workspace_id, deployment.connection_id)
        if not deployment.enabled:
            self._disconnect_if_needed(plugin, creds, previous_enabled, previous_mode)
            self.deployments.set_connection_state(workspace_id, deployment.id, ChannelConnectionState.DISCONNECTED)
            self.state.notify_reload()
            return replace(
                deployment,
                channel_settings=replace(
                    settings, connection_state=ChannelConnectionState.DISCONNECTED, connection_error=None
                ),
            )
        if (
            previous_enabled
            and previous_mode is ChannelReceiveMode.WEBHOOK
            and settings.receive_mode is not ChannelReceiveMode.WEBHOOK
        ):
            self._safe_delete_webhook(plugin, creds)
        if settings.receive_mode is ChannelReceiveMode.WEBHOOK:
            return self._connect_webhook(workspace_id, deployment, plugin, creds, settings)
        self._safe_delete_webhook(plugin, creds) if deployment.channel == "telegram" else None
        self.deployments.set_connection_state(workspace_id, deployment.id, ChannelConnectionState.CONNECTED)
        self.state.notify_reload()
        return replace(
            deployment,
            channel_settings=replace(
                settings, connection_state=ChannelConnectionState.CONNECTED, connection_error=None
            ),
        )

    def disconnect(self, workspace_id: WorkspaceId, deployment: DeploymentRecord) -> None:
        if deployment.connection_id is None or deployment.channel is None or deployment.channel_settings is None:
            return
        if deployment.enabled and deployment.channel_settings.receive_mode is ChannelReceiveMode.WEBHOOK:
            plugin = self.connections.plugin(deployment.channel)
            creds = self.connections.credentials(workspace_id, deployment.connection_id)
            self._safe_delete_webhook(plugin, creds)
        self.state.notify_reload()

    def reconnect_connection(self, workspace_id: WorkspaceId, connection_id: ConnectionId) -> None:
        """Called when a connection's token is replaced (spec P4-08 item 4)."""
        target = self.deployments.find_by_connection(workspace_id, connection_id)
        if target is None or not target.enabled:
            return
        if target.settings.receive_mode is ChannelReceiveMode.WEBHOOK and self.https_public_url:
            plugin = self.connections.plugin(target.channel)
            creds = self.connections.credentials(workspace_id, connection_id)
            url = self._webhook_url(target.channel, target.deployment_id)
            try:
                plugin.connect_webhook(creds, url, target.settings.webhook_secret or self.new_secret(32))
                self.deployments.set_connection_state(
                    workspace_id, target.deployment_id, ChannelConnectionState.CONNECTED
                )
            except ChannelSendError as error:
                self.deployments.set_connection_state(
                    workspace_id, target.deployment_id, ChannelConnectionState.ERROR, error.message
                )
        self.state.notify_reload()

    def _connect_webhook(
        self,
        workspace_id: WorkspaceId,
        deployment: DeploymentRecord,
        plugin: Any,
        creds: Mapping[str, str],
        settings: ChannelDeploymentSettings,
    ) -> DeploymentRecord:
        assert deployment.channel is not None
        url = self._webhook_url(deployment.channel, deployment.id)
        try:
            plugin.connect_webhook(creds, url, settings.webhook_secret or self.new_secret(32))
        except ChannelSendError as error:
            self.deployments.set_connection_state(
                workspace_id, deployment.id, ChannelConnectionState.ERROR, error.message
            )
            raise ChannelConnectError(error.message) from error
        self.deployments.set_connection_state(workspace_id, deployment.id, ChannelConnectionState.CONNECTED)
        self.state.notify_reload()
        return replace(
            deployment,
            channel_settings=replace(
                settings, connection_state=ChannelConnectionState.CONNECTED, connection_error=None
            ),
        )

    def _disconnect_if_needed(
        self,
        plugin: Any,
        creds: Mapping[str, str],
        previous_enabled: bool,
        previous_mode: ChannelReceiveMode | None,
    ) -> None:
        if previous_enabled and previous_mode is ChannelReceiveMode.WEBHOOK:
            self._safe_delete_webhook(plugin, creds)

    @staticmethod
    def _safe_delete_webhook(plugin: Any, creds: Mapping[str, str]) -> None:
        try:
            plugin.disconnect_webhook(creds)
        except ChannelSendError:
            logger.warning("Ignoring failure while deleting webhook during disconnect")

    def _webhook_url(self, channel: str, deployment_id: DeploymentId) -> str:
        base = self.https_public_url
        if not base:
            raise PublicHttpsRequiredError
        return f"{base}/hooks/channels/{channel}/{deployment_id}"

    def _check_mode(self, channel: str, supported: Sequence[ChannelReceiveMode], mode: ChannelReceiveMode) -> None:
        if mode not in supported:
            raise InvalidDeploymentSettingsError(f"{channel} does not support receive mode {mode.value}.")
        if mode is ChannelReceiveMode.WEBHOOK and not self.https_public_url:
            raise PublicHttpsRequiredError


# ---------- inbound chat & button handling ----------


@dataclass(frozen=True, slots=True)
class ChannelChatService:
    """Channel-neutral chat orchestration for Telegram and Discord deployments (specs P4-08 C, P4-12)."""

    connections: ConnectionService
    deployments: ChannelDeploymentStore
    seen_chats: ChannelSeenChatStore
    state: ChannelStateStore
    chat: ChatService
    approvals: ApprovalService
    events: RunEventStream
    clock: Callable[[], datetime]
    inbound_queue: ChannelInboundQueue | None = None
    questions: WorkflowQuestions | None = None
    new_token: Callable[[int], str] = secrets.token_urlsafe

    def accept_webhook(
        self,
        channel: str,
        deployment_id: DeploymentId,
        secret_header: str | None,
        payload: Mapping[str, Any],
    ) -> bool:
        """Verify secret token and enqueue an inbound webhook update. Returns False when unauthorized (HTTP 403)."""
        target = self.deployments.get_target(deployment_id)
        if target is None or target.channel != channel:
            return False
        expected = target.settings.webhook_secret
        if not expected or not secret_header or not hmac.compare_digest(secret_header, expected):
            return False
        if not target.enabled or target.settings.receive_mode is not ChannelReceiveMode.WEBHOOK:
            return True
        parsed = self.connections.plugin(channel).parse_update(payload)
        if parsed is None or self.inbound_queue is None:
            return True
        if isinstance(parsed, InboundButtonPress):
            self.inbound_queue.enqueue_button(deployment_id, parsed)
        else:
            self.inbound_queue.enqueue_message(deployment_id, parsed)
        return True

    def handle_message(self, deployment_id: DeploymentId, message: InboundMessage) -> None:
        target = self.deployments.get_target(deployment_id)
        if target is None or not target.enabled:
            return
        if not self.state.mark_seen_update(deployment_id, message.update_id, ttl_seconds=UPDATE_DEDUP_SECONDS):
            return
        self._record_seen(target, message)
        if not self._scope_allows(target, message):
            return
        if not may_write(target, message.sender_id):
            self._send_text(target, message.chat_id, NOT_ALLOWED_REPLY, markdown=False)
            return
        text = (message.text or "").strip()
        if not text:
            reply = PRIVATE_TEXT_ONLY_REPLY if target.channel == ChannelName.TELEGRAM else TEXT_ONLY_REPLY
            self._send_text(target, message.chat_id, reply, markdown=False)
            return
        if self._handle_command(target, message, text):
            return
        self._start_and_deliver(target, message, text)

    def handle_button(self, deployment_id: DeploymentId, press: InboundButtonPress) -> None:
        target = self.deployments.get_target(deployment_id)
        if target is None or not target.enabled:
            return
        if not self.state.mark_seen_update(deployment_id, press.update_id, ttl_seconds=UPDATE_DEDUP_SECONDS):
            return
        if press.callback_data.startswith((QUESTION_CALLBACK_PREFIX, MENU_CALLBACK_PREFIX)):
            self._handle_value_button(target, press)
            return
        plugin = self.connections.plugin(target.channel)
        creds = self.connections.credentials(target.workspace_id, target.connection_id)
        token = (
            press.callback_data.removeprefix(BUTTON_CALLBACK_PREFIX)
            if press.callback_data.startswith(BUTTON_CALLBACK_PREFIX)
            else ""
        )
        action_data = self.state.get_button_action(token) if token else None
        if action_data is None or action_data.deployment_id != deployment_id:
            if press.callback_id:
                plugin.answer_callback(creds, press.callback_id, EXPIRED_BUTTON_REPLY)
            return
        if press.sender_id != action_data.expected_sender_id:
            if press.callback_id:
                plugin.answer_callback(creds, press.callback_id, WRONG_USER_BUTTON_REPLY)
            return
        caller = self._caller(target, press.sender_id, press.sender_name, press.sender_username)
        if not self._apply_button_answer(caller, action_data, plugin, creds, press):
            return
        plugin.edit_message(
            creds,
            MessageEdit(
                chat=press.chat_id,
                message_id=press.message_id,
                text=action_data.prompt_text,
                buttons=action_data.buttons,
                chosen_id=press.callback_data,
            ),
        )
        if press.callback_id:
            plugin.answer_callback(creds, press.callback_id)
        # The resumed run's task sends the answer: its delivery was stored before the buttons went out.
        plugin.send_typing(creds, press.chat_id)

    def _handle_value_button(self, target: ChannelDeploymentTarget, press: InboundButtonPress) -> None:
        """A press is a message with the button's value: it answers the question of that button, or starts the
        workflow of the bot (spec W10-11, item 4)."""
        message = InboundMessage(
            update_id=press.update_id,
            chat_id=press.chat_id,
            chat_kind=press.chat_kind,
            chat_title=press.sender_name,
            sender_id=press.sender_id,
            sender_name=press.sender_name,
            sender_username=press.sender_username,
        )
        conversation: Any = None
        if self.questions is not None and may_write(target, press.sender_id):
            if press.callback_data.startswith(QUESTION_CALLBACK_PREFIX):
                subject = f"{target.channel}:{press.sender_id}"
                conversation = self.questions.asked_on(target.deployment_id, subject, press.message_id)
            elif self.questions.starts_workflow(target.app_id):
                conversation = LATEST_CONVERSATION
        if press.callback_id:
            creds = self.connections.credentials(target.workspace_id, target.connection_id)
            notice = None if conversation else EXPIRED_BUTTON_REPLY
            self.connections.plugin(target.channel).answer_callback(creds, press.callback_id, notice)
        if conversation:
            value = press.callback_data.partition(":")[2]
            pressed = {PRESSED_VALUE: value}
            if press.callback_data.startswith(QUESTION_CALLBACK_PREFIX):
                pressed[PRESSED_ON] = press.message_id
            self._start_and_deliver(target, message, value, conversation=conversation, variables=pressed)

    def deliver(self, run_id: RunId) -> None:
        """Send what a channel run ended or paused with. Does nothing for other runs, and until the run stops.

        Called when the run's task ends and right after its delivery is stored, because either may come first; the
        claim lets only one of them send. Never waits, so no worker is held while the model answers."""
        pending = self.state.get_pending_delivery(run_id)
        if pending is None:
            return
        outcome = self._outcome(run_id, pending.read_from)
        if outcome is None:
            return
        if not self.state.claim_delivery(run_id, pending.read_from, ttl_seconds=PENDING_DELIVERY_TTL_SECONDS):
            return
        self.state.pop_pending_delivery(run_id)
        target = self.deployments.get_target(pending.deployment_id)
        if target is None or not target.enabled:
            return
        event = outcome.event
        if isinstance(event, MessageEnd):
            self._deliver_answer(target, pending.chat_id, outcome.text, outcome.sources)
        elif isinstance(event, RunError):
            self._send_text(target, pending.chat_id, event.message or UNEXPECTED_ERROR_REPLY, markdown=False)
        elif isinstance(event, InputRequired):
            self._handle_input_required(target, run_id, event.requests, replace(pending, read_from=outcome.cursor))

    def deliver_post(self, message_id: RunId) -> None:
        """Send a message the agent added without being asked, once, unless the person may no longer use the bot."""
        post = self.deployments.posted(message_id)
        target = self.deployments.get_target(post.deployment_id) if post else None
        if post is None or target is None or not target.enabled:
            return
        if not may_write(target, post.subject.partition(":")[2]):
            return
        if self.state.claim_delivery(message_id, POSTED, ttl_seconds=PENDING_DELIVERY_TTL_SECONDS):
            self._send_text(target, post.scope.partition(":")[2], post.text, markdown=True)

    def _outcome(self, run_id: RunId, read_from: str) -> _Outcome | None:
        """What the run published after `read_from`, up to its end or pause; None while it still works."""
        cursor, chunks, sources = read_from, [], []
        while batch := self.events.read(run_id, cursor, READ_NOW_MS):
            for stored in batch:
                cursor, event = stored.event_id, stored.event
                if isinstance(event, TextDelta):
                    chunks.append(event.text)
                elif isinstance(event, Retrieval):
                    sources = event.sources
                elif isinstance(event, MessageEnd | RunError | Stopped | InputRequired):
                    return _Outcome(event, "".join(chunks), sources, cursor)
        return None

    def _record_seen(self, target: ChannelDeploymentTarget, message: InboundMessage) -> None:
        self.seen_chats.record(
            target.workspace_id,
            target.connection_id,
            ChatInfo(
                id=message.sender_id if message.chat_kind == "private" else message.chat_id,
                title=message.sender_name if message.chat_kind == "private" else message.chat_title,
                kind=message.chat_kind,
                username=message.sender_username if message.chat_kind == "private" else None,
            ),
            self.clock(),
        )

    def _scope_allows(self, target: ChannelDeploymentTarget, message: InboundMessage) -> bool:
        if target.channel == ChannelName.TELEGRAM:
            if message.chat_kind != "private":
                notice = f"group-notice:{message.chat_id}"
                if self.state.mark_seen_update(target.deployment_id, notice, ttl_seconds=GROUP_NOTICE_SECONDS):
                    self._send_text(target, message.chat_id, PRIVATE_TEXT_ONLY_REPLY, markdown=False)
                return False
            return True
        if target.channel == ChannelName.DISCORD:
            if message.chat_kind == "private":
                return True
            return target.settings.discord_scope is DiscordReplyScope.DM_AND_MENTIONS and message.is_mention
        return message.chat_kind == "private"

    def _handle_command(self, target: ChannelDeploymentTarget, message: InboundMessage, text: str) -> bool:
        lower = text.split()[0].lower()
        if lower == "/new":
            self.state.mark_new_conversation(target.deployment_id, message.sender_id, _scope(message))
            if self.questions is not None:
                subject = f"{target.channel}:{message.sender_id}"
                self.questions.cancel(target.deployment_id, subject, _scope(message))
            self._send_text(target, message.chat_id, NEW_CONVERSATION_REPLY, markdown=False)
            return True
        if lower == "/start" and target.channel == ChannelName.TELEGRAM:
            if target.settings.welcome_message:
                self._send_text(target, message.chat_id, target.settings.welcome_message, markdown=True)
            return True
        return False

    def _start_and_deliver(
        self,
        target: ChannelDeploymentTarget,
        message: InboundMessage,
        text: str,
        *,
        conversation: Any = LATEST_CONVERSATION,
        variables: Mapping[str, str] | None = None,
    ) -> None:
        caller = self._caller(target, message.sender_id, message.sender_name, message.sender_username)
        if conversation == LATEST_CONVERSATION:
            force_new = self.state.consume_new_conversation(target.deployment_id, message.sender_id, _scope(message))
            conversation = None if (not target.history_enabled or force_new) else LATEST_CONVERSATION
        try:
            started = self.chat.start(caller, conversation, text, scope=_scope(message), variables=variables)
        except (RateLimitedError, TooManyActiveRunsError):
            self._send_text(target, message.chat_id, RATE_LIMIT_REPLY, markdown=False)
            return
        except InvalidQuestionError:
            self._send_text(target, message.chat_id, TEXT_ONLY_REPLY, markdown=False)
            return
        pending = PendingChannelDelivery(
            workspace_id=target.workspace_id,
            deployment_id=target.deployment_id,
            connection_id=target.connection_id,
            chat_id=message.chat_id,
            sender_id=message.sender_id,
            sender_name=message.sender_name,
            sender_username=message.sender_username,
            read_from=started.read_from,
        )
        self.state.store_pending_delivery(started.run_id, pending, ttl_seconds=PENDING_DELIVERY_TTL_SECONDS)
        creds = self.connections.credentials(target.workspace_id, target.connection_id)
        self.connections.plugin(target.channel).send_typing(creds, message.chat_id)
        self.deliver(started.run_id)

    def _handle_input_required(
        self,
        target: ChannelDeploymentTarget,
        run_id: RunId,
        requests: Sequence[InputRequest],
        pending: PendingChannelDelivery,
    ) -> None:
        # Stored before anyone can answer, so the resumed run always finds where to reply.
        self.state.store_pending_delivery(run_id, pending, ttl_seconds=PENDING_DELIVERY_TTL_SECONDS)
        admin_waiting = any(req.approver is ToolApprover.ADMIN for req in requests)
        if admin_waiting:
            self._send_text(target, pending.chat_id, WAITING_ADMIN_REPLY, markdown=False)
        unsupported = [
            req
            for req in requests
            if req.approver is not ToolApprover.ADMIN
            and not self._send_question_buttons(target, run_id, req, pending.chat_id, pending.sender_id)
        ]
        if not unsupported:
            return
        if not admin_waiting:
            self._send_text(target, pending.chat_id, UNSUPPORTED_QUESTION_REPLY, markdown=False)
        caller = self._caller(target, pending.sender_id, pending.sender_name, pending.sender_username)
        for req in unsupported:
            self._cancel_unsupported(caller, run_id, req)

    def _send_question_buttons(
        self,
        target: ChannelDeploymentTarget,
        run_id: RunId,
        req: InputRequest,
        chat_id: str,
        sender_id: str,
    ) -> bool:
        choices = _button_choices(req)
        if choices is None:
            return False
        prompt_text = (req.message or req.label or "Please choose:").strip()
        buttons: list[ChannelButton] = []
        pending_tokens: list[tuple[str, InputAction, str | None]] = []
        for label, action, option_id in choices:
            token = self.new_token(12)
            buttons.append(ChannelButton(id=f"{BUTTON_CALLBACK_PREFIX}{token}", label=label))
            pending_tokens.append((token, action, option_id))
        button_tuple = tuple(buttons)
        for token, action, option_id in pending_tokens:
            self.state.store_button_action(
                token,
                ButtonActionData(
                    deployment_id=target.deployment_id,
                    run_id=run_id,
                    request_id=ApprovalId(req.request_id),
                    expected_sender_id=sender_id,
                    action=action,
                    option_id=option_id,
                    prompt_text=prompt_text,
                    buttons=button_tuple,
                ),
                ttl_seconds=BUTTON_TOKEN_TTL_SECONDS,
            )
        plugin = self.connections.plugin(target.channel)
        creds = self.connections.credentials(target.workspace_id, target.connection_id)
        prepared = plugin.prepare(prompt_text, markdown=True)
        try:
            plugin.send_buttons(creds, chat_id, prepared[0], button_tuple)
        except ChannelSendError:
            logger.warning("Failed to send buttons on %s deployment %s", target.channel, target.deployment_id)
        return True

    def _cancel_unsupported(self, caller: EndUserCaller, run_id: RunId, req: InputRequest) -> None:
        try:
            run = self.chat.run(caller, run_id)
            self.approvals.answer(caller, run, ApprovalId(req.request_id), InputAction.CANCEL)
        except (AlreadyDecidedError, ApprovalNotFoundError, NotApproverError):
            logger.info("A question of run %s was already settled", run_id)

    def _apply_button_answer(
        self,
        caller: EndUserCaller,
        action_data: ButtonActionData,
        plugin: Any,
        creds: Mapping[str, str],
        press: InboundButtonPress,
    ) -> bool:
        content = {CHOSEN: [action_data.option_id]} if action_data.option_id is not None else None
        try:
            run = self.chat.run(caller, action_data.run_id)
            self.approvals.answer(caller, run, action_data.request_id, action_data.action, content)
            return True
        except (AlreadyDecidedError, ApprovalNotFoundError, NotApproverError):
            if press.callback_id:
                plugin.answer_callback(creds, press.callback_id, EXPIRED_BUTTON_REPLY)
            return False

    def _caller(
        self, target: ChannelDeploymentTarget, sender_id: str, sender_name: str, sender_username: str | None
    ) -> EndUserCaller:
        subject = f"{target.channel}:{sender_id}"
        end_user_id = self.deployments.upsert_channel_end_user(
            target.workspace_id, target.app_id, target.deployment_id, subject
        )
        attrs: dict[str, str] = {}
        if sender_name:
            attrs["name"] = sender_name
        if sender_username:
            attrs["username"] = sender_username
        return EndUserCaller(
            workspace_id=target.workspace_id,
            app_id=target.app_id,
            deployment_id=target.deployment_id,
            end_user_id=end_user_id,
            attributes=attrs,
        )

    def _deliver_answer(
        self, target: ChannelDeploymentTarget, chat_id: str, answer: str, sources: list[RetrievedSource]
    ) -> None:
        text = answer_text(answer, sources, listed=target.settings.show_sources)
        if not text:
            return
        self._send_text(target, chat_id, text, markdown=True)

    def _send_text(self, target: ChannelDeploymentTarget, chat_id: str, text: str, *, markdown: bool) -> None:
        try:
            parts = self.connections.prepare(target.workspace_id, target.connection_id, text, markdown=markdown)
            for part in parts:
                message = replace(part, mention_everyone=target.settings.mention_everyone)
                self.connections.deliver(target.workspace_id, target.connection_id, chat_id, message)
        except ChannelSendError:
            logger.warning("Channel send refused on %s deployment %s", target.channel, target.deployment_id)


def _scope(message: InboundMessage) -> str:
    """A user's private chat and each channel they write in are separate conversations (spec P4-15)."""
    return f"{message.chat_kind}:{message.chat_id}"


def answer_text(answer: str, sources: Sequence[RetrievedSource], *, listed: bool) -> str:
    """An answer as a chat app shows it: with one line per cited document at the end, or without its markers."""
    if not sources:
        return answer.strip()
    if not listed:
        numbers = "|".join(str(source.position) for source in sources)
        return re.sub(rf"[ \t]*\[(?:{numbers})\](?!\()", "", answer).strip()
    documents: dict[str, list[str]] = {}
    for source in sources:
        documents.setdefault(source.document_name, []).append(f"[{source.position}]")
    lines = [f"{''.join(numbers)} {name}".rstrip() for name, numbers in documents.items()]
    return "\n".join((answer.strip(), "", *lines))


def _button_choices(req: InputRequest) -> list[tuple[str, InputAction, str | None]] | None:
    if req.kind is InputKind.CONFIRM:
        return [("Yes", InputAction.ACCEPT, None), ("No", InputAction.DECLINE, None)]
    if req.kind is InputKind.CHOOSE and not req.multiple:
        if not req.options or len(req.options) > MAX_BUTTON_OPTIONS:
            return None
        if any(len(opt.label) > MAX_BUTTON_LABEL_LENGTH for opt in req.options):
            return None
        return [(opt.label, InputAction.ACCEPT, opt.id) for opt in req.options]
    return None
