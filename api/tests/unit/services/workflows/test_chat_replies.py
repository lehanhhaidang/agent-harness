"""The Reply step and what a chat reads when a run ends (spec W10-10)."""

from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID, uuid4

import pytest

from enums.workflows import RunTrigger
from libs.caller import WorkspaceId
from services.channels.contracts import LinkButton
from services.workflows.reports import Report
from services.workflows.run_contracts import NewRun, NodeFailedError, ReplyTarget, SendDraft, SendLaterError
from tests.unit.services.workflows.support import Bench, bench, node
from tests.unit.services.workflows.test_containers import edge

CONVERSATION, CONNECTION = uuid4(), uuid4()


@dataclass
class Chats:
    place: ReplyTarget | None = field(default_factory=lambda: ReplyTarget(CONNECTION, "42"))
    kept: dict[UUID, str] = field(default_factory=dict)
    said: list[str] = field(default_factory=list)
    """Said in a conversation outside chat apps."""

    def target(self, workspace_id: WorkspaceId, conversation_id: UUID) -> ReplyTarget | None:
        del workspace_id
        return self.place if conversation_id == CONVERSATION else None

    def keep(self, workspace_id: WorkspaceId, conversation_id: UUID, message_id: UUID, text: str) -> None:
        del workspace_id
        assert conversation_id == CONVERSATION
        self.kept[message_id] = text

    def say(self, run_id: UUID, workspace_id: WorkspaceId, conversation_id: UUID, message_id: UUID, text: str) -> None:
        del run_id
        self.keep(workspace_id, conversation_id, message_id, text)
        self.said.append(text)

    def asked(self, run_id: UUID) -> None:
        del run_id


@dataclass
class Channels:
    sent: list[tuple[str, str, str]] = field(default_factory=list)
    drafts: list[SendDraft] = field(default_factory=list)
    failures: list[Exception] = field(default_factory=list)

    def compose(self, workspace_id: WorkspaceId, connection_id: str, draft: SendDraft) -> list[str]:
        del workspace_id, connection_id
        self.drafts.append(draft)
        return [draft.text] if draft.text else []

    def send(self, workspace_id: WorkspaceId, connection_id: str, chat: str, message: Any) -> str:
        del workspace_id
        if self.failures:
            raise self.failures.pop(0)
        self.sent.append((connection_id, chat, message))
        return str(len(self.sent))


@dataclass
class World:
    bench: Bench
    chats: Chats
    channels: Channels
    later: list[Any]

    def run(self, trigger: RunTrigger = RunTrigger.CHAT, chat: UUID | None = CONVERSATION, **reply: Any) -> Any:
        nodes = [node("start", "start"), node("reply", "reply", **{"message": "BTC 60", **reply}), node("end", "end")]
        graph = {"version": 1, "nodes": nodes, "edges": [edge("start", "reply"), edge("reply", "end")]}
        execution = {"chat": str(chat)} if chat else {}
        new = NewRun(self.bench.workflow_id, 1, trigger, graph, {}, None, execution)
        run_id = self.bench.service.runs.create(self.bench.workspace_id, new)
        self.bench.service.advance(run_id)
        while self.later:
            self.later.clear()
            self.bench.service.advance(run_id)
        return self.bench.nodes(run_id)["reply"]


@pytest.fixture
def world() -> World:
    chats, channels, later = Chats(), Channels(), []
    tools: Any = {"chats": chats, "channels": channels, "later": lambda run, seconds: later.append((run, seconds))}
    return World(bench(**tools), chats, channels, later)


def test_the_message_goes_to_the_conversation_and_stays_in_it(world: World) -> None:
    done = world.run()
    assert (done.outputs["message_ids"], world.channels.sent) == (["1"], [(str(CONNECTION), "42", "BTC 60")])
    assert list(world.chats.kept.values()) == ["BTC 60"]


def test_buttons_and_format_are_passed_on(world: World) -> None:
    world.run(format="plain", buttons=[[{"text": "Open", "url": "https://a.example"}]])
    [draft] = world.channels.drafts
    assert (draft.markdown, draft.buttons) == (False, ((LinkButton("Open", "https://a.example"),),))


def test_a_run_without_a_conversation_cannot_reply(world: World) -> None:
    failed = world.run(RunTrigger.SCHEDULE, chat=None)
    assert (failed.error_code, world.channels.sent) == ("no_chat", [])


def test_a_closed_chat_gets_nothing(world: World) -> None:
    world.chats.place = None
    assert (world.run().error_code, world.chats.kept) == ("chat_closed", {})


def test_a_refused_message_is_not_kept(world: World) -> None:
    world.channels.failures = [NodeFailedError("send_refused", "Blocked.")]
    assert (world.run().error_code, world.chats.kept) == ("send_refused", {})


def test_a_busy_platform_is_tried_again_and_the_text_kept_once(world: World) -> None:
    world.channels.failures = [SendLaterError("Busy.", None)]
    assert world.run().outputs["message_ids"] == ["1"]
    assert list(world.chats.kept.values()) == ["BTC 60"]


def test_a_conversation_outside_chat_apps_takes_text_only(world: World) -> None:
    world.chats.place = ReplyTarget(None, "")
    assert world.run().status == "succeeded"
    assert (world.channels.sent, world.chats.said) == ([], ["BTC 60"])
    refused = world.run(buttons=[[{"text": "Open", "url": "https://a.example"}]])
    assert refused.error_code == "reply_text_only"


def test_a_test_sends_nothing_and_shows_the_message(world: World) -> None:
    shown = world.run(RunTrigger.TEST, chat=None)
    assert (shown.status, shown.outputs) == (
        "succeeded",
        {"message_ids": [], "message": "BTC 60", "answer": None, "button": None},
    )
    assert (world.channels.sent, world.chats.kept) == ([], {})


OUTPUTS: dict[str, Any] = {"price": 60, "tags": ["a"]}


def test_what_the_person_reads_when_the_run_ends() -> None:
    report = Report(uuid4(), failed_text="Sorry.", chat_run_id=uuid4())
    assert report.answer(succeeded=True, outputs={"price": "60"}) == "60"
    assert report.answer(succeeded=True, outputs=OUTPUTS) == 'price: 60\ntags: ["a"]'
    assert report.answer(succeeded=True, outputs={}) == ""
    assert report.answer(succeeded=False, outputs=OUTPUTS) == "Sorry."
    assert "went wrong" in replace(report, failed_text=" ").answer(succeeded=False, outputs={})
    assert Report.from_dict(report.to_dict()) == report
