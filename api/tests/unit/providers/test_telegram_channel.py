"""The Telegram channel plugin's check (spec P4-08, item 3)."""

from collections.abc import Callable

import httpx
import pytest

from enums.channels import ChannelErrorKind
from providers.channel.telegram import TelegramChannelPlugin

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
