"""Channel deployment lifecycle and inbound chat orchestration tests (specs P4-08 part C, P4-12)."""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

import pytest

from adapters.crypto.credential_cipher import AesGcmCredentialCipher
from enums.approvals import InputAction, InputKind
from enums.channels import (
    ChannelAccessMode,
    ChannelConnectionState,
    ChannelReceiveMode,
)
from enums.chat import ChatErrorCode, MessageStatus
from enums.deployments import DeploymentKind
from enums.tool_policy import ToolApprover
from libs.caller import AppId, ChatCaller, DeploymentId, EndUserId, WorkspaceId
from libs.rate_limits import RateLimitedError
from services.approvals.contracts import ApprovalId
from services.channels.chat import (
    EXPIRED_BUTTON_REPLY,
    NEW_CONVERSATION_REPLY,
    NOT_ALLOWED_REPLY,
    PRIVATE_TEXT_ONLY_REPLY,
    RATE_LIMIT_REPLY,
    UNSUPPORTED_QUESTION_REPLY,
    WAITING_ADMIN_REPLY,
    WRONG_USER_BUTTON_REPLY,
    ButtonActionData,
    ChannelChatService,
    ChannelDeploymentLifecycle,
    PendingChannelDelivery,
)
from services.channels.contracts import (
    AllowedChannelUser,
    ChannelAccount,
    ChannelDeploymentSettings,
    ChatInfo,
    ConnectionId,
    InboundButtonPress,
    InboundMessage,
    NewConnection,
)
from services.channels.service import ConnectionService
from services.channels.settings import ChannelDeploymentTarget, PostedMessage
from services.chat.contracts import ConversationId, Owner, RunId, RunRecord, StartedRun, StoredEvent
from services.chat.events import (
    InputOptionView,
    InputRequest,
    InputRequired,
    MessageEnd,
    Retrieval,
    RetrievedSource,
    RunError,
    RunEvent,
    TextDelta,
    Usage,
)
from services.deployments.contracts import (
    ChannelConnectionInUseError,
    DeploymentPatch,
    DeploymentRecord,
    InvalidDeploymentSettingsError,
    PublicHttpsRequiredError,
)
from tests.fakes.accounts import FIXED_NOW
from tests.fakes.channels import FakeChannelCatalog, FakeChannelPlugin, FixedUsages, InMemoryConnections

WS = WorkspaceId(UUID("00000000-0000-0000-0000-000000000001"))
APP = AppId(UUID("00000000-0000-0000-0000-000000000002"))
DEP = DeploymentId(UUID("00000000-0000-0000-0000-000000000003"))
CONN = ConnectionId(UUID("00000000-0000-0000-0000-000000000004"))
RUN_ID = RunId(UUID("00000000-0000-0000-0000-000000000005"))
CONV_ID = ConversationId(UUID("00000000-0000-0000-0000-000000000006"))
REQ_ID = ApprovalId(UUID("00000000-0000-0000-0000-000000000007"))


@dataclass
class FakeSeenChats:
    recorded: list[ChatInfo] = field(default_factory=list)

    def record(self, workspace_id: WorkspaceId, connection_id: ConnectionId, chat: ChatInfo, now: datetime) -> None:
        del workspace_id, connection_id, now
        self.recorded.append(chat)

    def list(self, workspace_id: WorkspaceId, connection_id: ConnectionId, *, limit: int = 50) -> list[ChatInfo]:
        del workspace_id, connection_id, limit
        return list(self.recorded)


@dataclass
class FakeChannelDeploymentStore:
    target: ChannelDeploymentTarget | None = None
    states: list[tuple[ChannelConnectionState, str | None]] = field(default_factory=list)
    users: dict[str, EndUserId] = field(default_factory=dict)
    posts: dict[RunId, PostedMessage] = field(default_factory=dict)

    def posted(self, message_id: UUID) -> PostedMessage | None:
        return self.posts.get(RunId(message_id))

    def get_target(self, deployment_id: DeploymentId) -> ChannelDeploymentTarget | None:
        return self.target if self.target and self.target.deployment_id == deployment_id else None

    def find_by_connection(
        self, workspace_id: WorkspaceId, connection_id: ConnectionId
    ) -> ChannelDeploymentTarget | None:
        del workspace_id
        return self.target if self.target and self.target.connection_id == connection_id else None

    def list_active_runner_targets(self) -> list[ChannelDeploymentTarget]:
        return [self.target] if self.target and self.target.enabled else []

    def set_connection_state(
        self,
        workspace_id: WorkspaceId,
        deployment_id: DeploymentId,
        state: ChannelConnectionState,
        error: str | None = None,
    ) -> None:
        del workspace_id, deployment_id
        self.states.append((state, error))

    def upsert_channel_end_user(
        self, workspace_id: WorkspaceId, app_id: AppId, deployment_id: DeploymentId, subject: str
    ) -> EndUserId:
        del workspace_id, app_id, deployment_id
        if subject not in self.users:
            self.users[subject] = EndUserId(uuid4())
        return self.users[subject]


@dataclass
class FakeChannelState:
    seen: set[tuple[DeploymentId, str]] = field(default_factory=set)
    buttons: dict[str, ButtonActionData] = field(default_factory=dict)
    pending: dict[RunId, PendingChannelDelivery] = field(default_factory=dict)
    claims: set[tuple[RunId, str]] = field(default_factory=set)
    new_conv: set[tuple[DeploymentId, str, str]] = field(default_factory=set)
    reloads: int = 0

    def mark_seen_update(self, deployment_id: DeploymentId, update_id: str, *, ttl_seconds: int) -> bool:
        del ttl_seconds
        key = (deployment_id, update_id)
        if key in self.seen:
            return False
        self.seen.add(key)
        return True

    def store_button_action(self, token: str, data: ButtonActionData, *, ttl_seconds: int) -> None:
        del ttl_seconds
        self.buttons[token] = data

    def get_button_action(self, token: str) -> ButtonActionData | None:
        return self.buttons.get(token)

    def store_pending_delivery(self, run_id: RunId, data: PendingChannelDelivery, *, ttl_seconds: int) -> None:
        del ttl_seconds
        self.pending[run_id] = data

    def get_pending_delivery(self, run_id: RunId) -> PendingChannelDelivery | None:
        return self.pending.get(run_id)

    def claim_delivery(self, run_id: RunId, read_from: str, *, ttl_seconds: int) -> bool:
        del ttl_seconds
        if (run_id, read_from) in self.claims:
            return False
        self.claims.add((run_id, read_from))
        return True

    def pop_pending_delivery(self, run_id: RunId) -> PendingChannelDelivery | None:
        return self.pending.pop(run_id, None)

    def mark_new_conversation(self, deployment_id: DeploymentId, sender_id: str, scope: str) -> None:
        self.new_conv.add((deployment_id, sender_id, scope))

    def consume_new_conversation(self, deployment_id: DeploymentId, sender_id: str, scope: str) -> bool:
        key = (deployment_id, sender_id, scope)
        if key in self.new_conv:
            self.new_conv.remove(key)
            return True
        return False

    def notify_reload(self) -> None:
        self.reloads += 1


@dataclass
class FakeEventStream:
    batches: list[list[StoredEvent]] = field(default_factory=list)

    def position(self, run_id: RunId) -> str:
        del run_id
        return "0-0"

    def publish(self, run_id: RunId, event: RunEvent) -> str:
        del run_id, event
        return "1-0"

    def read(self, run_id: RunId, after: str, block_ms: int) -> list[StoredEvent]:
        del run_id, after, block_ms
        return self.batches.pop(0) if self.batches else []


@dataclass
class FakeChatService:
    started: list[tuple[ChatCaller, Any, str]] = field(default_factory=list)
    rate_limit: bool = False
    scopes: list[str | None] = field(default_factory=list)

    def start(
        self, caller: ChatCaller, conversation_id: Any, question: str, *, scope: str | None = None, **more: Any
    ) -> StartedRun:
        if self.rate_limit:
            raise RateLimitedError(5)
        self.started.append((caller, conversation_id, question))
        self.scopes.append(scope)
        self.variables = more.get("variables")
        return StartedRun(run_id=RUN_ID, conversation_id=CONV_ID, read_from="0-0")

    def run(self, caller: ChatCaller, run_id: RunId) -> RunRecord:
        owner = Owner(caller.workspace_id, caller.app_id, caller.deployment_id, caller.end_user_id)
        return RunRecord(
            run_id=run_id,
            conversation_id=CONV_ID,
            owner=owner,
            query="hi",
            variables={},
            status=MessageStatus.WAITING,
            answer="",
            error_code=None,
        )

    def position(self, run_id: RunId) -> str:
        del run_id
        return "0-0"


@dataclass
class FakeApprovalService:
    answered: list[tuple[ApprovalId, InputAction, Mapping[str, Any] | None]] = field(default_factory=list)

    def answer(
        self,
        caller: ChatCaller,
        run: RunRecord,
        request_id: ApprovalId,
        action: InputAction,
        content: Mapping[str, Any] | None = None,
    ) -> None:
        del caller, run
        self.answered.append((request_id, action, content))


def _make_harness(
    *,
    channel: str = "telegram",
    settings: ChannelDeploymentSettings | None = None,
    events: list[list[StoredEvent]] | None = None,
    public_url: str | None = "https://bot.example.com",
    show_sources: bool = False,
):
    plugin = FakeChannelPlugin()
    object.__setattr__(plugin, "_channel_name", channel)
    manifest = replace(
        plugin.manifest,
        name=channel,
        receive_modes=(
            (ChannelReceiveMode.GATEWAY,)
            if channel == "discord"
            else (ChannelReceiveMode.WEBHOOK, ChannelReceiveMode.POLLING)
        ),
    )

    class NamedFakePlugin(FakeChannelPlugin):
        @property
        def manifest(self):
            return manifest

    named = NamedFakePlugin()
    cipher = AesGcmCredentialCipher(b"0" * 32)
    conn_store = InMemoryConnections()
    conn_store.create(
        WS,
        NewConnection(
            id=CONN,
            channel=channel,
            name="Test bot",
            account=ChannelAccount(id="100", name="Bot", username="test_bot"),
            encrypted_credentials=cipher.encrypt('{"token":"good-bot-0123456789"}', f"channel-connection:{WS}:{CONN}"),
        ),
        max_per_workspace=20,
    )
    seen = FakeSeenChats()
    connections = ConnectionService(
        catalog=FakeChannelCatalog(named),
        store=conn_store,
        cipher=cipher,
        usages=FixedUsages(),
        new_id=lambda: CONN,
        seen_chats=seen,
    )
    default_settings = settings or ChannelDeploymentSettings(
        receive_mode=ChannelReceiveMode.GATEWAY if channel == "discord" else ChannelReceiveMode.WEBHOOK,
        webhook_secret="sec_123" if channel == "telegram" else None,
        show_sources=show_sources,
    )
    target = ChannelDeploymentTarget(
        workspace_id=WS,
        app_id=APP,
        deployment_id=DEP,
        connection_id=CONN,
        channel=channel,
        name="Bot dep",
        enabled=True,
        history_enabled=True,
        settings=default_settings,
    )
    dep_store = FakeChannelDeploymentStore(target=target)
    state = FakeChannelState()
    chat = FakeChatService()
    approvals = FakeApprovalService()
    stream = FakeEventStream(batches=list(events or []))
    lifecycle = ChannelDeploymentLifecycle(
        connections=connections, deployments=dep_store, state=state, public_url=public_url
    )
    service = ChannelChatService(
        connections=connections,
        deployments=dep_store,
        seen_chats=seen,
        state=state,
        chat=chat,  # type: ignore[arg-type]
        approvals=approvals,  # type: ignore[arg-type]
        events=stream,  # type: ignore[arg-type]
        clock=lambda: FIXED_NOW,
    )
    return service, lifecycle, named, dep_store, state, seen, chat, approvals


def _stored(event: RunEvent, eid: str = "1-0") -> StoredEvent:
    return StoredEvent(event_id=eid, event=event)


@pytest.mark.parametrize(
    ("shown", "text"), [(False, "Hello!"), (True, "Hello [1]!\n\n[1] Policy.pdf")], ids=["hidden", "shown"]
)
def test_telegram_normal_reply_sends_typing_and_answer(shown: bool, text: str) -> None:
    events = [
        [
            _stored(
                Retrieval(
                    run_id=RUN_ID,
                    conversation_id=CONV_ID,
                    created_at=FIXED_NOW,
                    sources=[
                        RetrievedSource(
                            position=1,
                            knowledge_base_id=UUID(int=1),
                            document_id=UUID(int=2),
                            document_name="Policy.pdf",
                            segment_id=UUID(int=3),
                            page=1,
                            score=0.9,
                            excerpt="...",
                        )
                    ],
                ),
                "1-0",
            ),
            _stored(TextDelta(run_id=RUN_ID, conversation_id=CONV_ID, created_at=FIXED_NOW, text="Hello [1]!"), "2-0"),
            _stored(
                MessageEnd(run_id=RUN_ID, conversation_id=CONV_ID, created_at=FIXED_NOW, usage=Usage(), latency_ms=10),
                "3-0",
            ),
        ]
    ]
    service, _, plugin, _, _, seen, chat, _ = _make_harness(events=events, show_sources=shown)
    msg = InboundMessage("u1", "42", "private", "Dang", "42", "Dang", "dang", "Hi bot")

    service.handle_message(DEP, msg)
    service.handle_message(DEP, msg)  # duplicate update_id ignored

    assert len(chat.started) == 1
    assert plugin.typings == ["42"]
    assert plugin.sent == [("42", f"md:{text}")]
    assert len(seen.recorded) == 1


def _answer(text: str) -> list[StoredEvent]:
    meta = {"run_id": RUN_ID, "conversation_id": CONV_ID, "created_at": FIXED_NOW}
    return [
        _stored(TextDelta(**meta, text=text), "1-0"),
        _stored(MessageEnd(**meta, usage=Usage(), latency_ms=5), "2-0"),
    ]


def test_a_message_returns_before_the_answer_and_the_run_sends_it_once() -> None:
    service, _, plugin, _, state, _, chat, _ = _make_harness(events=[[], _answer("Later")])

    service.handle_message(DEP, InboundMessage("w1", "42", "private", "Dang", "42", "Dang", None, "slow one"))
    assert (len(chat.started), plugin.sent, RUN_ID in state.pending) == (1, [], True)

    service.deliver(RUN_ID)
    service.deliver(RUN_ID)
    assert plugin.sent == [("42", "md:Later")]
    assert state.pending == {}


def test_two_deliveries_that_both_see_the_end_send_one_reply() -> None:
    service, _, plugin, _, state, _, _, _ = _make_harness(events=[[], _answer("Once"), _answer("Once")])
    service.handle_message(DEP, InboundMessage("w2", "42", "private", "Dang", "42", "Dang", None, "hi"))
    pending = state.pending[RUN_ID]

    service.deliver(RUN_ID)
    state.pending[RUN_ID] = pending  # the other caller had read it before it was removed
    service.deliver(RUN_ID)

    assert plugin.sent == [("42", "md:Once")]


def test_a_run_without_a_channel_delivery_is_left_alone() -> None:
    service, _, plugin, _, _, _, _, _ = _make_harness(events=[_answer("Widget")])

    service.deliver(RUN_ID)

    assert plugin.sent == []


def test_a_failed_run_sends_its_error() -> None:
    error = RunError(
        run_id=RUN_ID,
        conversation_id=CONV_ID,
        created_at=FIXED_NOW,
        code=ChatErrorCode.INTERNAL_ERROR,
        status=500,
        message="The model is down.",
    )
    service, _, plugin, _, _, _, _, _ = _make_harness(events=[[], [_stored(error)]])

    service.handle_message(DEP, InboundMessage("w3", "42", "private", "Dang", "42", "Dang", None, "hi"))
    service.deliver(RUN_ID)

    assert plugin.sent == [("42", "The model is down.")]


def test_allowlist_blocks_unlisted_user_but_records_them_for_add_people() -> None:
    settings = ChannelDeploymentSettings(
        receive_mode=ChannelReceiveMode.POLLING,
        access_mode=ChannelAccessMode.ALLOWLIST,
        allowed_users=(AllowedChannelUser(id="99", name="VIP"),),
    )
    service, _, plugin, _, _, seen, chat, _ = _make_harness(settings=settings)

    service.handle_message(DEP, InboundMessage("u2", "42", "private", "Stranger", "42", "Stranger", "str", "Hi"))

    assert chat.started == []
    assert plugin.sent == [("42", NOT_ALLOWED_REPLY)]
    assert seen.recorded[0].id == "42"


def test_telegram_rejects_groups_and_media_and_handles_commands() -> None:
    settings = ChannelDeploymentSettings(receive_mode=ChannelReceiveMode.POLLING, welcome_message="Welcome!")
    service, _, plugin, _, _, _, chat, _ = _make_harness(settings=settings)

    service.handle_message(DEP, InboundMessage("u3", "-100", "group", "Team", "42", "Dang", None, "Hi"))
    service.handle_message(DEP, InboundMessage("u4", "42", "private", "Dang", "42", "Dang", None, None))
    service.handle_message(DEP, InboundMessage("u5", "42", "private", "Dang", "42", "Dang", None, "/start"))
    service.handle_message(DEP, InboundMessage("u6", "42", "private", "Dang", "42", "Dang", None, "/new"))

    assert chat.started == []
    assert plugin.sent == [
        ("-100", PRIVATE_TEXT_ONLY_REPLY),
        ("42", PRIVATE_TEXT_ONLY_REPLY),
        ("42", "md:Welcome!"),
        ("42", NEW_CONVERSATION_REPLY),
    ]


def test_telegram_tells_each_group_only_once_that_it_reads_private_chats() -> None:
    service, _, plugin, _, _, _, chat, _ = _make_harness()

    for update, group in (("g1", "-100"), ("g2", "-100"), ("g3", "-200"), ("g4", "-100")):
        service.handle_message(DEP, InboundMessage(update, group, "group", "Team", "42", "Dang", None, "Hi"))

    assert chat.started == []
    assert plugin.sent == [("-100", PRIVATE_TEXT_ONLY_REPLY), ("-200", PRIVATE_TEXT_ONLY_REPLY)]


@pytest.mark.parametrize("allowed", [False, True])
def test_the_bot_may_notify_everyone_only_when_the_deployment_allows_it(allowed: bool) -> None:
    settings = ChannelDeploymentSettings(receive_mode=ChannelReceiveMode.GATEWAY)
    _, lifecycle, *_ = _make_harness(channel="discord", settings=settings)
    patch = DeploymentPatch(fields=frozenset({"mention_everyone"}), mention_everyone=allowed)
    settings = lifecycle.validate_update("discord", settings, patch)
    service, _, plugin, *_ = _make_harness(channel="discord", settings=settings)

    service.handle_message(DEP, InboundMessage("e1", "42", "private", "Dang", "42", "Dang", None, "/new"))

    assert plugin.everyone == [allowed]


def test_a_private_chat_and_each_channel_are_separate_conversations() -> None:
    service, _, _, _, _, _, chat, _ = _make_harness(
        channel="discord", settings=ChannelDeploymentSettings(receive_mode=ChannelReceiveMode.GATEWAY)
    )

    def say(update: str, chat_id: str, kind: Any, text: str) -> None:
        service.handle_message(DEP, InboundMessage(update, chat_id, kind, "x", "7", "Dang", None, text, True))

    say("s1", "900", "private", "a secret")
    say("s2", "100", "channel", "hello")
    say("s3", "200", "channel", "hello")
    say("s4", "100", "channel", "/new")
    say("s5", "900", "private", "still here")
    say("s6", "100", "channel", "fresh start")

    assert chat.scopes == ["private:900", "channel:100", "channel:200", "private:900", "channel:100"]
    assert [conversation for _, conversation, _ in chat.started] == ["latest"] * 4 + [None]


def test_discord_scope_answers_dm_and_mentions_only() -> None:
    events = [
        [
            _stored(TextDelta(run_id=RUN_ID, conversation_id=CONV_ID, created_at=FIXED_NOW, text="Pong"), "1-0"),
            _stored(
                MessageEnd(run_id=RUN_ID, conversation_id=CONV_ID, created_at=FIXED_NOW, usage=Usage(), latency_ms=5),
                "2-0",
            ),
        ]
    ]
    service, _, plugin, _, _, _, chat, _ = _make_harness(channel="discord", events=events)

    service.handle_message(
        DEP, InboundMessage("m1", "ch1", "channel", "S / #gen", "u1", "Alex", "alex", "noise", False)
    )
    assert chat.started == []

    service.handle_message(DEP, InboundMessage("m2", "ch1", "channel", "S / #gen", "u1", "Alex", "alex", "ping", True))
    assert len(chat.started) == 1
    assert plugin.sent == [("ch1", "md:Pong")]


def test_rate_limited_user_gets_polite_reply() -> None:
    service, _, plugin, _, _, _, chat, _ = _make_harness()
    chat.rate_limit = True

    service.handle_message(DEP, InboundMessage("u7", "42", "private", "Dang", "42", "Dang", None, "spam"))

    assert plugin.sent == [("42", RATE_LIMIT_REPLY)]


def test_ask_buttons_and_admin_approval_resume_flow() -> None:
    ask_event = InputRequired(
        run_id=RUN_ID,
        conversation_id=CONV_ID,
        created_at=FIXED_NOW,
        requests=[
            InputRequest(
                request_id=REQ_ID,
                tool="ask_user",
                approver=ToolApprover.END_USER,
                expires_at=FIXED_NOW,
                kind=InputKind.CHOOSE,
                message="Pick one",
                options=[InputOptionView(id="a", label="Alpha"), InputOptionView(id="b", label="Beta")],
            )
        ],
    )
    after_click = [
        _stored(TextDelta(run_id=RUN_ID, conversation_id=CONV_ID, created_at=FIXED_NOW, text="Done!"), "2-0"),
        _stored(
            MessageEnd(run_id=RUN_ID, conversation_id=CONV_ID, created_at=FIXED_NOW, usage=Usage(), latency_ms=5),
            "3-0",
        ),
    ]
    service, _, plugin, _, state, _, _, approvals = _make_harness(events=[[_stored(ask_event)], after_click])

    service.handle_message(DEP, InboundMessage("u8", "42", "private", "Dang", "42", "Dang", None, "run"))
    assert len(plugin.buttons_sent) == 1
    cb_data = plugin.buttons_sent[0][2][0].id

    # Another user cannot click the button
    service.handle_button(DEP, InboundButtonPress("u9", "42", "btn-1", "999", "Other", cb_data, callback_id="cb1"))
    assert plugin.callbacks[-1] == ("cb1", WRONG_USER_BUTTON_REPLY)
    assert approvals.answered == []

    # Original user clicks Alpha
    service.handle_button(DEP, InboundButtonPress("u10", "42", "btn-1", "42", "Dang", cb_data, callback_id="cb2"))
    assert approvals.answered == [(REQ_ID, InputAction.ACCEPT, {"choice": ["a"]})]
    assert plugin.edits[0][3] == cb_data
    assert plugin.sent == []

    # The resumed run's task delivers the answer, once.
    service.deliver(RUN_ID)
    service.deliver(RUN_ID)
    assert plugin.sent[-1] == ("42", "md:Done!")

    # Expired/unknown button token
    service.handle_button(DEP, InboundButtonPress("u11", "42", "btn-1", "42", "Dang", "req:nope", callback_id="cb3"))
    assert plugin.callbacks[-1] == ("cb3", EXPIRED_BUTTON_REPLY)


def test_admin_approval_stores_pending_delivery_and_resumes() -> None:
    admin_req = InputRequired(
        run_id=RUN_ID,
        conversation_id=CONV_ID,
        created_at=FIXED_NOW,
        requests=[
            InputRequest(
                request_id=REQ_ID,
                tool="send_email",
                approver=ToolApprover.ADMIN,
                expires_at=FIXED_NOW,
                kind=InputKind.APPROVAL,
            )
        ],
    )
    resumed = [
        _stored(TextDelta(run_id=RUN_ID, conversation_id=CONV_ID, created_at=FIXED_NOW, text="Approved!"), "2-0"),
        _stored(
            MessageEnd(run_id=RUN_ID, conversation_id=CONV_ID, created_at=FIXED_NOW, usage=Usage(), latency_ms=5),
            "3-0",
        ),
    ]
    service, _, plugin, _, state, _, _, _ = _make_harness(events=[[_stored(admin_req)], resumed])

    service.handle_message(DEP, InboundMessage("u12", "42", "private", "Dang", "42", "Dang", None, "email boss"))
    assert plugin.sent == [("42", WAITING_ADMIN_REPLY)]
    assert RUN_ID in state.pending

    service.deliver(RUN_ID)
    assert plugin.sent[-1] == ("42", "md:Approved!")


def test_unsupported_form_question_is_cancelled_gracefully() -> None:
    form_req = InputRequired(
        run_id=RUN_ID,
        conversation_id=CONV_ID,
        created_at=FIXED_NOW,
        requests=[
            InputRequest(
                request_id=REQ_ID,
                tool="ask_user",
                approver=ToolApprover.END_USER,
                expires_at=FIXED_NOW,
                kind=InputKind.FORM,
                message="Fill form",
                form={"type": "object", "properties": {}},
            )
        ],
    )
    continued = [
        _stored(TextDelta(run_id=RUN_ID, conversation_id=CONV_ID, created_at=FIXED_NOW, text="Continued"), "2-0"),
        _stored(
            MessageEnd(run_id=RUN_ID, conversation_id=CONV_ID, created_at=FIXED_NOW, usage=Usage(), latency_ms=5),
            "3-0",
        ),
    ]
    service, _, plugin, _, _, _, _, approvals = _make_harness(events=[[_stored(form_req)], continued])

    service.handle_message(DEP, InboundMessage("u13", "42", "private", "Dang", "42", "Dang", None, "ask form"))
    assert approvals.answered == [(REQ_ID, InputAction.CANCEL, None)]
    service.deliver(RUN_ID)
    assert plugin.sent == [("42", UNSUPPORTED_QUESTION_REPLY), ("42", "md:Continued")]


def test_lifecycle_requires_https_for_webhook_and_verifies_secret() -> None:
    service, lifecycle, plugin, _, state, _, _, _ = _make_harness(public_url="http://localhost:3000")

    with pytest.raises(PublicHttpsRequiredError):
        lifecycle.prepare_create(WS, CONN, ChannelReceiveMode.WEBHOOK)

    assert not service.accept_webhook("telegram", DEP, "wrong", {"update_id": 1})
    assert service.accept_webhook("telegram", DEP, "sec_123", {"update_id": 1})

    dep = DeploymentRecord(
        id=DEP,
        app_id=APP,
        kind=DeploymentKind.CHANNEL,
        name="Bot",
        code="c",
        enabled=True,
        site_key=None,
        allowed_origins=(),
        anonymous_enabled=False,
        jwt_issuer=None,
        jwt_audience=None,
        jwks_url=None,
        signing_keys=(),
        created_at=FIXED_NOW,
        connection_id=CONN,
        channel="telegram",
        channel_settings=ChannelDeploymentSettings(receive_mode=ChannelReceiveMode.POLLING),
    )
    lifecycle.sync_live(WS, dep, previous_enabled=False, previous_mode=None)
    assert state.reloads == 1
    assert plugin.disconnected == 1

    updated = lifecycle.validate_update(
        "telegram",
        ChannelDeploymentSettings(receive_mode=ChannelReceiveMode.POLLING),
        DeploymentPatch(fields=frozenset({"welcome_message"}), welcome_message="  Hello  "),
    )
    assert updated.welcome_message == "Hello"


def test_prepare_swap_validates_channel_kind_and_availability() -> None:
    _, lifecycle, _, _, _, _, _, _ = _make_harness(channel="telegram")
    store = lifecycle.connections.store
    cipher = lifecycle.connections.cipher
    second_tg = ConnectionId(uuid4())
    discord_conn = ConnectionId(uuid4())
    store.create(
        WS,
        NewConnection(
            id=second_tg,
            channel="telegram",
            name="Backup Telegram",
            account=ChannelAccount(id="200", name="Backup", username="backup_bot"),
            encrypted_credentials=cipher.encrypt(
                '{"token":"good-bot-9876543210"}', f"channel-connection:{WS}:{second_tg}"
            ),
        ),
        max_per_workspace=20,
    )
    store.create(
        WS,
        NewConnection(
            id=discord_conn,
            channel="discord",
            name="Discord bot",
            account=ChannelAccount(id="300", name="Discord", username="disc_bot"),
            encrypted_credentials=cipher.encrypt(
                '{"token":"good-bot-5555555555"}', f"channel-connection:{WS}:{discord_conn}"
            ),
        ),
        max_per_workspace=20,
    )
    current = ChannelDeploymentSettings(
        receive_mode=ChannelReceiveMode.POLLING,
        connection_state=ChannelConnectionState.CONNECTED,
        connection_error="stale error",
        webhook_secret="sec_123",
    )

    swapped = lifecycle.prepare_swap(WS, "telegram", second_tg, current)
    assert swapped.connection_state is ChannelConnectionState.DISCONNECTED
    assert swapped.connection_error is None
    assert swapped.webhook_secret == "sec_123"

    with pytest.raises(InvalidDeploymentSettingsError):
        lifecycle.prepare_swap(WS, "telegram", discord_conn, current)

    with pytest.raises(ChannelConnectionInUseError):
        lifecycle.prepare_swap(WS, "telegram", CONN, current)


def test_a_posted_message_is_sent_once_to_the_chat_of_its_conversation() -> None:
    service, _, plugin, *_ = _make_harness()
    assert isinstance(service.deployments, FakeChannelDeploymentStore)
    service.deployments.posts[RUN_ID] = PostedMessage(DEP, "private:42", "telegram:42", "Refund ready.")

    service.deliver_post(RUN_ID)
    service.deliver_post(RUN_ID)

    assert plugin.sent == [("42", "md:Refund ready.")]


def test_a_posted_message_is_not_sent_when_the_bot_is_off_or_the_person_was_removed() -> None:
    service, _, plugin, *_ = _make_harness()
    store = service.deployments
    assert isinstance(store, FakeChannelDeploymentStore)
    assert store.target is not None
    store.posts[RUN_ID] = PostedMessage(DEP, "private:42", "telegram:42", "Refund ready.")
    on = store.target

    store.target = replace(on, enabled=False)
    service.deliver_post(RUN_ID)
    store.target = replace(on, settings=replace(on.settings, access_mode=ChannelAccessMode.ALLOWLIST, allowed_users=()))
    service.deliver_post(RUN_ID)

    assert plugin.sent == []
