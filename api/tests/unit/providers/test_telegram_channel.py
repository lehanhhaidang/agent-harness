"""The Telegram channel plugin's check (spec P4-08, item 3)."""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from enums.channels import ChannelErrorKind
from providers.channel.telegram import TelegramChannelPlugin
from services.channels.contracts import ChannelSendError

TOKEN = "123456789:AAH-abcdefghijklmnopqrstuvwxyz012345"

type Handler = Callable[[httpx.Request], httpx.Response]


class MockOutbound:
    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.requests: list[httpx.Request] = []

    def client(self) -> httpx.Client:
        def record(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return self.handler(request)

        return httpx.Client(transport=httpx.MockTransport(record))

    def async_client(self) -> httpx.AsyncClient:
        raise NotImplementedError


def test_get_me_names_the_bot() -> None:
    bot = {"id": 42, "is_bot": True, "first_name": "Shop help", "username": "shop_help_bot"}
    outbound = MockOutbound(lambda _: httpx.Response(200, json={"ok": True, "result": bot}))

    check = TelegramChannelPlugin(outbound).check({"bot_token": TOKEN})

    assert check.ok
    assert check.account is not None
    assert (check.account.id, check.account.name, check.account.username) == ("42", "Shop help", "shop_help_bot")
    assert str(outbound.requests[0].url) == f"https://api.telegram.org/bot{TOKEN}/getMe"


def test_a_malformed_token_is_refused_without_calling_telegram() -> None:
    outbound = MockOutbound(lambda _: httpx.Response(200, json={"ok": True}))

    check = TelegramChannelPlugin(outbound).check({"bot_token": "123/../../evil"})

    assert (check.ok, check.error_kind, outbound.requests) == (False, ChannelErrorKind.INVALID_CREDENTIALS, [])


def raise_connect(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("no route", request=request)


@pytest.mark.parametrize(
    ("handler", "kind"),
    [
        (lambda _: httpx.Response(401, json={"ok": False, "error_code": 401}), ChannelErrorKind.INVALID_CREDENTIALS),
        (lambda _: httpx.Response(502, text="bad gateway"), ChannelErrorKind.UNAVAILABLE),
        (lambda _: httpx.Response(200, text="not json"), ChannelErrorKind.UNAVAILABLE),
        (raise_connect, ChannelErrorKind.UNAVAILABLE),
    ],
)
def test_failures_are_named_and_never_show_the_token(handler: Handler, kind: ChannelErrorKind) -> None:
    check = TelegramChannelPlugin(MockOutbound(handler)).check({"bot_token": TOKEN})

    assert (check.ok, check.error_kind) == (False, kind)
    assert check.message is not None
    assert TOKEN.split(":")[1] not in check.message


# ---------- sending (spec P4-08, part B) ----------

CREDENTIALS = {"bot_token": TOKEN}


def answer(status: int, **body: Any) -> Handler:
    return lambda _: httpx.Response(status, json=body)


def test_markdown_becomes_entities_and_long_text_is_split() -> None:
    plugin = TelegramChannelPlugin(MockOutbound(answer(200, ok=True)))

    [formatted] = plugin.prepare("**Gold** is up", markdown=True)
    long = plugin.prepare(("line\n" * 1500).strip(), markdown=False)

    assert (formatted.text.strip(), [e["type"] for e in formatted.formatting]) == ("Gold is up", ["bold"])
    assert len(long) == 2
    assert all(len(part.text) <= 4096 and not part.formatting for part in long)


def test_a_sent_message_returns_its_id() -> None:
    outbound = MockOutbound(answer(200, ok=True, result={"message_id": 77}))
    message = TelegramChannelPlugin(outbound).prepare("Hello", markdown=False)[0]

    assert TelegramChannelPlugin(outbound).send(CREDENTIALS, "@news", message) == "77"
    assert json.loads(outbound.requests[0].content) == {"chat_id": "@news", "text": "Hello"}


def test_refused_formatting_is_sent_again_as_plain_text() -> None:
    replies = iter(
        [
            httpx.Response(
                400, json={"ok": False, "error_code": 400, "description": "Bad Request: can't parse entities"}
            ),
            httpx.Response(200, json={"ok": True, "result": {"message_id": 5}}),
        ]
    )
    outbound = MockOutbound(lambda _: next(replies))
    plugin = TelegramChannelPlugin(outbound)

    assert plugin.send(CREDENTIALS, "42", plugin.prepare("**Hi**", markdown=True)[0]) == "5"
    assert "entities" not in json.loads(outbound.requests[1].content)


def raise_read_timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("slow", request=request)


@pytest.mark.parametrize(
    ("handler", "kind", "text"),
    [
        (answer(429, ok=False, error_code=429, parameters={"retry_after": 30}), "temporary", "slow down"),
        (
            answer(403, ok=False, error_code=403, description="Forbidden: bot was blocked by the user"),
            "refused",
            "started",
        ),
        (answer(400, ok=False, error_code=400, description="Bad Request: chat not found"), "refused", "does not exist"),
        (answer(400, ok=False, error_code=400, description="Bad Request: not enough rights"), "refused", "admin"),
        (answer(401, ok=False, error_code=401, description="Unauthorized"), "credentials", "no longer accepts"),
        (raise_connect, "temporary", "could not be reached"),
        (raise_read_timeout, "unknown", "may or may not"),
    ],
)
def test_send_failures_say_whether_to_retry(handler: Handler, kind: str, text: str) -> None:
    plugin = TelegramChannelPlugin(MockOutbound(handler))

    with pytest.raises(ChannelSendError) as raised:
        plugin.send(CREDENTIALS, "42", plugin.prepare("Hello", markdown=False)[0])

    assert (raised.value.kind, text in raised.value.message) == (kind, True)
    assert TOKEN.split(":")[1] not in raised.value.message
    if kind == "temporary" and raised.value.retry_after_seconds is not None:
        assert raised.value.retry_after_seconds == 30


def test_recent_chats_come_from_updates_newest_first() -> None:
    updates = [
        {"update_id": 1, "message": {"chat": {"id": 42, "type": "private", "first_name": "Dang", "username": "dang"}}},
        {
            "update_id": 2,
            "channel_post": {"chat": {"id": -100, "type": "channel", "title": "News", "username": "news"}},
        },
        {"update_id": 3, "message": {"chat": {"id": 42, "type": "private", "first_name": "Dang"}}},
    ]
    plugin = TelegramChannelPlugin(MockOutbound(answer(200, ok=True, result=updates)))

    chats = plugin.recent_chats(CREDENTIALS)

    assert [(c.id, c.title, c.kind) for c in chats] == [("42", "Dang", "private"), ("-100", "News", "channel")]


def test_recent_chats_explain_a_bot_on_a_webhook() -> None:
    plugin = TelegramChannelPlugin(MockOutbound(answer(409, ok=False, error_code=409, description="Conflict")))

    with pytest.raises(ChannelSendError, match="webhook"):
        plugin.recent_chats(CREDENTIALS)
