"""The Discord channel plugin's check, prepare, send, and recent chats (spec P4-11)."""

import json
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import httpx
import pytest

from enums.channels import ChannelErrorKind
from providers.channel.discord import DiscordChannelPlugin
from services.channels.contracts import (
    ChannelButton,
    ChannelSendError,
    LinkButton,
    MessageEdit,
    OutgoingFile,
    OutgoingMessage,
    ValueButton,
)

TOKEN = ".".join(["A" * 24, "B" * 6, "test_discord_hmac_0123456789"])
CREDENTIALS = {"bot_token": TOKEN}
CHANNEL_ID = "123456789012345678"
MESSAGE_ID = "222222222222222222"
USER_ID = "987654321098765432"
DM_CHANNEL_ID = "555555555555555555"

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


def answer(status: int, body: Any, headers: dict[str, str] | None = None) -> Handler:
    return lambda _: httpx.Response(status, json=body, headers=headers)


def raise_connect(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("no route", request=request)


def raise_read_timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("slow", request=request)


# ---------- check (spec P4-11, part A) ----------


def test_users_me_names_the_bot_and_sends_bot_header() -> None:
    bot = {"id": "111222333444555666", "bot": True, "username": "news_bot", "global_name": "News Bot"}
    outbound = MockOutbound(answer(200, bot))

    check = DiscordChannelPlugin(outbound).check(CREDENTIALS)

    assert check.ok
    assert check.account is not None
    assert (check.account.id, check.account.name, check.account.username) == (
        "111222333444555666",
        "News Bot",
        "news_bot",
    )
    req = outbound.requests[0]
    assert str(req.url) == "https://discord.com/api/v10/users/@me"
    assert req.headers["authorization"] == f"Bot {TOKEN}"
    assert req.headers["user-agent"].startswith("DiscordBot ")


def test_a_malformed_token_is_refused_without_calling_discord() -> None:
    outbound = MockOutbound(answer(200, {"id": "1", "bot": True}))

    check = DiscordChannelPlugin(outbound).check({"bot_token": "not a valid token"})

    assert (check.ok, check.error_kind, outbound.requests) == (False, ChannelErrorKind.INVALID_CREDENTIALS, [])


@pytest.mark.parametrize(
    ("handler", "kind"),
    [
        (answer(401, {"code": 0, "message": "401: Unauthorized"}), ChannelErrorKind.INVALID_CREDENTIALS),
        (answer(200, {"id": "1", "bot": False, "username": "human"}), ChannelErrorKind.INVALID_CREDENTIALS),
        (lambda _: httpx.Response(502, text="bad gateway"), ChannelErrorKind.UNAVAILABLE),
        (lambda _: httpx.Response(200, text="not json"), ChannelErrorKind.UNAVAILABLE),
        (raise_connect, ChannelErrorKind.UNAVAILABLE),
    ],
)
def test_check_failures_are_named_and_never_show_the_token(handler: Handler, kind: ChannelErrorKind) -> None:
    check = DiscordChannelPlugin(MockOutbound(handler)).check(CREDENTIALS)

    assert (check.ok, check.error_kind) == (False, kind)
    assert check.message is not None
    assert TOKEN.split(".")[2] not in check.message


# ---------- prepare (spec P4-11, part C) ----------


def test_markdown_stays_native_and_splits_at_2000_chars() -> None:
    plugin = DiscordChannelPlugin(MockOutbound(answer(200, {})))

    [short] = plugin.prepare("**Gold** is up", markdown=True)
    long = plugin.prepare(("line\n" * 600).strip(), markdown=True)

    assert short.text == "**Gold** is up"
    assert len(long) == 2
    assert all(len(part.text) <= 2000 for part in long)


@pytest.mark.parametrize("lang", ["python", ""])
def test_markdown_split_closes_and_reopens_fenced_code_blocks(lang: str) -> None:
    plugin = DiscordChannelPlugin(MockOutbound(answer(200, {})))
    code = f"```{lang}\n" + ("print('hello world')\n" * 130) + "```"

    parts = plugin.prepare(code, markdown=True)

    assert len(parts) >= 2
    assert all(len(part.text) <= 2000 for part in parts)
    assert parts[0].text.startswith(f"```{lang}\n")
    assert parts[0].text.endswith("\n```")
    assert parts[1].text.startswith(f"```{lang}\n")
    assert parts[-1].text.endswith("```")


@pytest.mark.parametrize("intro", ["", "Here is the file:\n"])
@pytest.mark.parametrize("body", ["x" * 5000, '{"a": 1, ' * 600])
def test_markdown_split_ends_for_one_long_line_inside_a_code_block(intro: str, body: str) -> None:
    plugin = DiscordChannelPlugin(MockOutbound(answer(200, {})))

    parts = plugin.prepare(f"{intro}```json\n{body}\n```", markdown=True)

    assert all(len(part.text) <= 2000 for part in parts)
    code = "".join(part.text.removeprefix(intro).replace("```json", "").replace("```", "") for part in parts)
    assert code.replace("\n", "").replace(" ", "") == body.replace(" ", "")


def test_plain_text_escapes_discord_markdown_and_splits_cleanly() -> None:
    plugin = DiscordChannelPlugin(MockOutbound(answer(200, {})))

    [escaped] = plugin.prepare("> **bold** _italic_ `code` ~strike~ ||spoiler||", markdown=False)
    long_escaped = plugin.prepare("*" * 1500, markdown=False)

    assert escaped.text == r"\> \*\*bold\*\* \_italic\_ \`code\` \~strike\~ \|\|spoiler\|\|"
    assert len(long_escaped) == 2
    assert all(len(part.text) <= 2000 for part in long_escaped)
    assert not long_escaped[0].text.endswith("\\")


# ---------- send (spec P4-11, part D) ----------


def test_send_to_channel_returns_message_id() -> None:
    outbound = MockOutbound(answer(200, {"id": "777888999"}))
    plugin = DiscordChannelPlugin(outbound)

    sent_id = plugin.send(CREDENTIALS, CHANNEL_ID, plugin.prepare("Hello", markdown=True)[0])

    assert sent_id == "777888999"
    assert str(outbound.requests[0].url) == f"https://discord.com/api/v10/channels/{CHANNEL_ID}/messages"
    assert json.loads(outbound.requests[0].content) == {
        "content": "Hello",
        "allowed_mentions": {"parse": ["users"]},
    }


def test_everyone_and_roles_are_notified_only_when_allowed() -> None:
    outbound = MockOutbound(answer(200, {"id": "1"}))
    plugin = DiscordChannelPlugin(outbound)
    message = plugin.prepare("@everyone Hello", markdown=True)[0]

    plugin.send(CREDENTIALS, CHANNEL_ID, message)
    plugin.send(CREDENTIALS, CHANNEL_ID, replace(message, mention_everyone=True))

    allowed = [json.loads(request.content)["allowed_mentions"]["parse"] for request in outbound.requests]
    assert allowed == [["users"], ["users", "roles", "everyone"]]


def test_send_to_user_opens_dm_then_posts_message() -> None:
    replies = iter(
        [
            httpx.Response(200, json={"id": DM_CHANNEL_ID, "type": 1}),
            httpx.Response(200, json={"id": "999000111"}),
        ]
    )
    outbound = MockOutbound(lambda _: next(replies))
    plugin = DiscordChannelPlugin(outbound)

    sent_id = plugin.send(CREDENTIALS, f"user:{USER_ID}", plugin.prepare("Hi there", markdown=True)[0])

    assert sent_id == "999000111"
    assert str(outbound.requests[0].url) == "https://discord.com/api/v10/users/@me/channels"
    assert json.loads(outbound.requests[0].content) == {"recipient_id": USER_ID}
    assert str(outbound.requests[1].url) == f"https://discord.com/api/v10/channels/{DM_CHANNEL_ID}/messages"


def test_invalid_target_is_refused_without_calling_discord() -> None:
    outbound = MockOutbound(answer(200, {"id": "1"}))
    plugin = DiscordChannelPlugin(outbound)

    with pytest.raises(ChannelSendError) as raised:
        plugin.send(CREDENTIALS, "@general", plugin.prepare("Hi", markdown=True)[0])

    assert (raised.value.kind, outbound.requests) == ("refused", [])


@pytest.mark.parametrize(
    ("handler", "kind", "text", "retry_after"),
    [
        (answer(429, {"message": "rate limited", "retry_after": 1.2}), "temporary", "slow down", 2),
        (answer(429, {"message": "rate limited"}, headers={"Retry-After": "4"}), "temporary", "slow down", 4),
        (answer(401, {"code": 0, "message": "401: Unauthorized"}), "credentials", "no longer accepts", None),
        (
            answer(403, {"code": 50007, "message": "Cannot send messages to this user"}),
            "refused",
            "DMs are closed",
            None,
        ),
        (answer(403, {"code": 50001, "message": "Missing Access"}), "refused", "permissions", None),
        (answer(403, {"code": 50013, "message": "Missing Permissions"}), "refused", "permissions", None),
        (answer(404, {"code": 10003, "message": "Unknown Channel"}), "refused", "does not exist", None),
        (answer(400, {"code": 50035, "message": "Invalid Form Body"}), "refused", "Invalid Form Body", None),
        (lambda _: httpx.Response(503, text="unavailable"), "temporary", "could not be reached", None),
        (raise_connect, "temporary", "could not be reached", None),
        (raise_read_timeout, "unknown", "may or may not", None),
    ],
)
def test_send_failures_say_whether_to_retry(handler: Handler, kind: str, text: str, retry_after: int | None) -> None:
    plugin = DiscordChannelPlugin(MockOutbound(handler))

    with pytest.raises(ChannelSendError) as raised:
        plugin.send(CREDENTIALS, CHANNEL_ID, plugin.prepare("Hello", markdown=True)[0])

    assert (raised.value.kind, text in raised.value.message) == (kind, True)
    assert TOKEN.split(".")[2] not in raised.value.message
    if retry_after is not None:
        assert raised.value.retry_after_seconds == retry_after


# ---------- recent_chats (spec P4-11, part B) ----------


def test_recent_chats_lists_text_and_announcement_channels_across_guilds() -> None:
    def route(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/users/@me/guilds"):
            return httpx.Response(200, json=[{"id": "2", "name": "Ops"}, {"id": "1", "name": "Alpha"}])
        if path.endswith("/guilds/1/channels"):
            return httpx.Response(
                200,
                json=[
                    {"id": "10", "name": "general", "type": 0, "position": 2},
                    {"id": "11", "name": "announcements", "type": 5, "position": 0},
                    {"id": "12", "name": "voice", "type": 2, "position": 1},
                    {"id": "13", "name": "category", "type": 4, "position": 0},
                ],
            )
        if path.endswith("/guilds/2/channels"):
            return httpx.Response(403, json={"code": 50001, "message": "Missing Access"})
        return httpx.Response(404, json={"code": 10003})

    outbound = MockOutbound(route)
    chats = DiscordChannelPlugin(outbound).recent_chats(CREDENTIALS)

    assert [(c.id, c.title, c.kind) for c in chats] == [
        ("11", "Alpha / #announcements", "channel"),
        ("10", "Alpha / #general", "channel"),
    ]
    assert outbound.requests[0].url.params["limit"] == "25"


def test_recent_chats_surfaces_revoked_token_and_rate_limit() -> None:
    with pytest.raises(ChannelSendError) as revoked:
        DiscordChannelPlugin(MockOutbound(answer(401, {"code": 0}))).recent_chats(CREDENTIALS)
    assert revoked.value.kind == "credentials"

    with pytest.raises(ChannelSendError) as limited:
        DiscordChannelPlugin(MockOutbound(answer(429, {"retry_after": 2.5}))).recent_chats(CREDENTIALS)
    assert (limited.value.kind, limited.value.retry_after_seconds) == ("temporary", 3)


# ---------- interactive buttons & typing (spec P4-12) ----------


def test_send_buttons_edit_message_and_typing_204() -> None:
    def route(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/typing"):
            return httpx.Response(204)
        return httpx.Response(200, json={"id": "msg-77"})

    outbound = MockOutbound(route)
    plugin = DiscordChannelPlugin(outbound)
    buttons = tuple(ChannelButton(f"req:{i}", f"Opt {i}") for i in range(6))

    msg_id = plugin.send_buttons(CREDENTIALS, CHANNEL_ID, OutgoingMessage("Choose"), buttons)
    plugin.edit_message(CREDENTIALS, MessageEdit(CHANNEL_ID, msg_id, "Choose", buttons, chosen_id="req:2"))
    plugin.send_typing(CREDENTIALS, CHANNEL_ID)

    assert msg_id == "msg-77"
    sent = json.loads(outbound.requests[0].content)
    assert [len(row["components"]) for row in sent["components"]] == [5, 1]
    edited = json.loads(outbound.requests[1].content)
    all_buttons = [b for row in edited["components"] for b in row["components"]]
    assert all(b["disabled"] is True for b in all_buttons)
    chosen = next(b for b in all_buttons if b["custom_id"] == "req:2")
    assert chosen["style"] == 3
    assert chosen["label"] == "✓ Opt 2"
    assert outbound.requests[2].url.path.endswith(f"/channels/{CHANNEL_ID}/typing")


def test_a_file_is_uploaded_without_text() -> None:
    outbound = MockOutbound(answer(200, {"id": "9"}))
    message = OutgoingMessage("", file=OutgoingFile("jobs.md", b"# Jobs"))

    sent = DiscordChannelPlugin(outbound).send(CREDENTIALS, CHANNEL_ID, message)

    [request] = outbound.requests
    assert (sent, request.url.path) == ("9", f"/api/v10/channels/{CHANNEL_ID}/messages")
    assert request.headers["content-type"].startswith("multipart/form-data")
    assert b'name="files[0]"; filename="jobs.md"' in request.content
    assert b"# Jobs" in request.content


ROWS = ((LinkButton("Open", "https://example.com/btc"),), (LinkButton("Help", "https://example.com/help"),))


def test_a_file_carries_text_buttons_and_silence() -> None:
    outbound = MockOutbound(answer(200, {"id": "9"}))
    message = OutgoingMessage("Gold", file=OutgoingFile("chart.png", b"PNG"), buttons=ROWS, silent=True)

    DiscordChannelPlugin(outbound).send(CREDENTIALS, CHANNEL_ID, message)

    body = outbound.requests[0].content.decode()
    payload = json.loads(body.split('name="payload_json"')[1].split("\r\n\r\n")[1].split("\r\n")[0])
    assert 'name="files[0]"; filename="chart.png"' in body
    assert (payload["content"], payload["flags"], payload["allowed_mentions"]) == ("Gold", 4096, {"parse": ["users"]})
    assert [row["components"] for row in payload["components"]] == [
        [{"type": 2, "style": 5, "label": "Open", "url": "https://example.com/btc"}],
        [{"type": 2, "style": 5, "label": "Help", "url": "https://example.com/help"}],
    ]


def test_a_text_is_replaced_and_failures_are_raised() -> None:
    outbound = MockOutbound(answer(200, {"id": "9"}))
    DiscordChannelPlugin(outbound).replace_text(
        CREDENTIALS, CHANNEL_ID, MESSAGE_ID, OutgoingMessage("Gold", buttons=ROWS)
    )

    [request] = outbound.requests
    body = json.loads(request.content)
    assert (request.method, request.url.path) == ("PATCH", f"/api/v10/channels/{CHANNEL_ID}/messages/{MESSAGE_ID}")
    assert (body["content"], len(body["components"])) == ("Gold", 2)
    refused = MockOutbound(answer(404, {"code": 10008, "message": "Unknown Message"}))
    with pytest.raises(ChannelSendError) as error:
        DiscordChannelPlugin(refused).replace_text(CREDENTIALS, CHANNEL_ID, MESSAGE_ID, OutgoingMessage("Gold"))
    assert error.value.kind == "refused"


@pytest.mark.parametrize("message_id", ["../../guilds/1", "", "12"])
def test_an_edit_of_something_that_is_not_a_message_id_calls_nothing(message_id: str) -> None:
    outbound = MockOutbound(answer(200, {}))
    with pytest.raises(ChannelSendError):
        DiscordChannelPlugin(outbound).replace_text(CREDENTIALS, CHANNEL_ID, message_id, OutgoingMessage("Gold"))
    assert outbound.requests == []


def test_a_value_button_comes_back_when_pressed() -> None:
    outbound = MockOutbound(lambda _: httpx.Response(200, json={"id": "9"}))
    DiscordChannelPlugin(outbound).send(
        {"bot_token": TOKEN}, CHANNEL_ID, OutgoingMessage("Buy?", buttons=((ValueButton("Yes", "wq:yes"),),))
    )
    [button] = json.loads(outbound.requests[-1].content)["components"][0]["components"]
    assert button == {"type": 2, "style": 2, "label": "Yes", "custom_id": "wq:yes"}
