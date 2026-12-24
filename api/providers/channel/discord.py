"""Discord bots through the Discord REST API v10 (spec P4-11).

The bot token travels in the Authorization header and must never appear in any error message or log line.
Malformed tokens and non-snowflake targets are rejected before calling Discord to avoid invalid-request bans.
"""

import json
import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

import httpx

from enums.channels import ChannelErrorKind, ChannelReceiveMode
from enums.providers import FieldType
from libs.outbound_http import OutboundHttp, OutboundRefusedError
from services.channels.contracts import (
    ChannelAccount,
    ChannelButton,
    ChannelCheck,
    ChannelPluginManifest,
    ChannelSendError,
    ChatInfo,
    InboundButtonPress,
    InboundMessage,
    LinkButton,
    MessageEdit,
    OutgoingFile,
    OutgoingMessage,
    ValueButton,
)
from services.providers.contracts import CredentialValues, FormField

API_BASE = "https://discord.com/api/v10"
USER_AGENT = "DiscordBot (https://github.com/lehanhhaidang/agent-harness, 1.0)"
CHECK_TIMEOUT_SECONDS = 10.0
SEND_TIMEOUT_SECONDS = 20.0
UPLOAD_TIMEOUT_SECONDS = 120.0
MAX_LENGTH = 2000
MAX_GUILDS = 25
TEXT_CHANNEL_TYPES = frozenset({0, 5})
"""GUILD_TEXT (0) and GUILD_ANNOUNCEMENT (5)."""

TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{20,}$")
SNOWFLAKE_PATTERN = re.compile(r"^\d{17,20}$")
DM_TARGET_PATTERN = re.compile(r"^user:(\d{17,20})$")
FENCE_PATTERN = re.compile(r"^(`{3,})([^\n`]*)$")
MARKDOWN_SPECIALS = re.compile(r"([\\*_~`|])")
QUOTE_PREFIX = re.compile(r"^(>+)", re.MULTILINE)

REFUSED = "Discord does not accept this bot token. Copy it again from the Discord Developer Portal."
UNREACHABLE = "Discord could not be reached. Try again in a moment."
REVOKED = "Discord no longer accepts this bot token. Paste a new one on Connections."
UNKNOWN = "Discord did not answer in time, so the message may or may not have been sent."
INVALID_TARGET = "Enter a Discord channel id (17-20 digits), or user:<user_id> for a direct message."
NO_CHANNEL = "This channel does not exist, or the bot cannot see it. Check the channel id."
NO_PERMISSION = "The bot cannot post in this channel: grant it View Channel and Send Messages permissions."
CANNOT_DM = "The bot cannot message this user: their DMs are closed, they blocked the bot, or they share no server."

MANIFEST = ChannelPluginManifest(
    name="discord",
    label="Discord",
    description="A Discord bot from the Discord Developer Portal.",
    credential_schema=(
        FormField(
            name="bot_token",
            label="Bot token",
            type=FieldType.SECRET,
            required=True,
            placeholder="MTk4NjIy...",
            help="From Discord Developer Portal: Application -> Bot -> Reset Token.",
        ),
    ),
    max_message_length=MAX_LENGTH,
    max_caption_length=MAX_LENGTH,
    buttons=True,
    receive_modes=(ChannelReceiveMode.GATEWAY,),
)


class DiscordChannelPlugin:
    def __init__(self, outbound: OutboundHttp) -> None:
        self._outbound = outbound

    @property
    def manifest(self) -> ChannelPluginManifest:
        return MANIFEST

    def check(self, credentials: CredentialValues) -> ChannelCheck:
        token = credentials.get("bot_token", "").strip()
        if not TOKEN_PATTERN.match(token):
            return ChannelCheck(ok=False, error_kind=ChannelErrorKind.INVALID_CREDENTIALS, message=REFUSED)
        try:
            status, body, _ = self._request("GET", "/users/@me", token, timeout=CHECK_TIMEOUT_SECONDS)
        except (httpx.HTTPError, OutboundRefusedError, ValueError):
            return ChannelCheck(ok=False, error_kind=ChannelErrorKind.UNAVAILABLE, message=UNREACHABLE)
        if status == 401:
            return ChannelCheck(ok=False, error_kind=ChannelErrorKind.INVALID_CREDENTIALS, message=REFUSED)
        if status != 200 or not isinstance(body, dict):
            return ChannelCheck(ok=False, error_kind=ChannelErrorKind.UNAVAILABLE, message=UNREACHABLE)
        if body.get("bot") is not True or "id" not in body:
            return ChannelCheck(ok=False, error_kind=ChannelErrorKind.INVALID_CREDENTIALS, message=REFUSED)
        username = str(body["username"]) if body.get("username") else None
        name = str(body.get("global_name") or username or "")
        return ChannelCheck(ok=True, account=ChannelAccount(id=str(body["id"]), name=name, username=username))

    def prepare(self, text: str, *, markdown: bool) -> list[OutgoingMessage]:
        """Split text within Discord's 2000-character limit.

        Markdown is kept native with fenced code blocks closed and reopened across splits;
        plain text escapes Discord Markdown syntax so characters render literally.
        """
        if not text:
            return [OutgoingMessage(text="")]
        parts = _split_markdown(text, MAX_LENGTH) if markdown else _split_plain(_escape_markdown(text), MAX_LENGTH)
        return [OutgoingMessage(text=part) for part in parts]

    def send(self, credentials: CredentialValues, chat: str, message: OutgoingMessage) -> str:
        token = credentials.get("bot_token", "").strip()
        channel_id = self._resolve_channel(token, chat)
        payload = _payload(message)
        status, body, retry_after = self._send_post(f"/channels/{channel_id}/messages", token, payload, message.file)
        if status in (200, 201) and isinstance(body, dict):
            return str(body.get("id", ""))
        raise _send_error(status, body, retry_after)

    def replace_text(self, credentials: CredentialValues, chat: str, message_id: str, message: OutgoingMessage) -> None:
        token = credentials.get("bot_token", "").strip()
        if not SNOWFLAKE_PATTERN.match(message_id):
            raise ChannelSendError("refused", "The message id is not a Discord message id (17-20 digits).")
        payload = {**_content(message.text, everyone=message.mention_everyone), "components": _links(message.buttons)}
        path = f"/channels/{self._resolve_channel(token, chat)}/messages/{message_id}"
        try:
            status, body, retry_after = self._request(
                "PATCH", path, token, body={"json": payload}, timeout=SEND_TIMEOUT_SECONDS
            )
        except (httpx.HTTPError, OutboundRefusedError, ValueError) as error:
            raise ChannelSendError("temporary", UNREACHABLE) from error
        if status != 200:
            raise _send_error(status, body, retry_after)

    def recent_chats(self, credentials: CredentialValues) -> list[ChatInfo]:
        token = credentials.get("bot_token", "").strip()
        guilds = self._list_guilds(token)
        chats: list[ChatInfo] = []
        for guild_id, guild_name in guilds:
            chats.extend(self._guild_channels(token, guild_id, guild_name))
        return chats

    def send_buttons(
        self, credentials: CredentialValues, chat: str, message: OutgoingMessage, buttons: Sequence[ChannelButton]
    ) -> str:
        token = credentials.get("bot_token", "").strip()
        channel_id = self._resolve_channel(token, chat)
        payload = {**_content(message.text), "components": _button_rows(buttons)}
        status, body, retry_after = self._send_post(f"/channels/{channel_id}/messages", token, payload)
        if status in (200, 201) and isinstance(body, dict):
            return str(body.get("id", ""))
        raise _send_error(status, body, retry_after)

    def edit_message(self, credentials: CredentialValues, edit: MessageEdit) -> None:
        """Disable all buttons and highlight the chosen option green with a checkmark (spec P4-12)."""
        token = credentials.get("bot_token", "").strip()
        try:
            channel_id = self._resolve_channel(token, edit.chat)
        except ChannelSendError:
            return
        payload = _content(edit.text[:MAX_LENGTH])
        if edit.buttons:
            payload["components"] = _button_rows(edit.buttons, disabled=True, chosen_id=edit.chosen_id)
        try:
            self._request(
                "PATCH",
                f"/channels/{channel_id}/messages/{edit.message_id}",
                token,
                body={"json": payload},
                timeout=CHECK_TIMEOUT_SECONDS,
            )
        except (httpx.HTTPError, OutboundRefusedError, ValueError):
            return

    def send_typing(self, credentials: CredentialValues, chat: str) -> None:
        token = credentials.get("bot_token", "").strip()
        try:
            channel_id = self._resolve_channel(token, chat)
            self._request("POST", f"/channels/{channel_id}/typing", token, timeout=CHECK_TIMEOUT_SECONDS)
        except (ChannelSendError, httpx.HTTPError, OutboundRefusedError, ValueError):
            return

    def connect_webhook(self, credentials: CredentialValues, url: str, secret_token: str) -> None:
        del credentials, url, secret_token
        raise ChannelSendError("refused", "Discord receives messages over the Gateway, not a webhook.")

    def disconnect_webhook(self, credentials: CredentialValues) -> None:
        del credentials

    def poll_updates(self, credentials: CredentialValues, *, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        del credentials, offset, timeout
        return []

    def answer_callback(self, credentials: CredentialValues, callback_id: str, text: str | None = None) -> None:
        del credentials, callback_id, text

    def parse_update(self, update: Mapping[str, Any]) -> InboundMessage | InboundButtonPress | None:
        del update
        return None

    def _resolve_channel(self, token: str, chat: str) -> str:
        target = chat.strip()
        if SNOWFLAKE_PATTERN.match(target):
            return target
        dm_match = DM_TARGET_PATTERN.match(target)
        if dm_match is None:
            raise ChannelSendError("refused", INVALID_TARGET)
        return self._open_dm(token, dm_match.group(1))

    def _open_dm(self, token: str, user_id: str) -> str:
        status, body, retry_after = self._send_post("/users/@me/channels", token, {"recipient_id": user_id})
        if status in (200, 201) and isinstance(body, dict) and body.get("id"):
            return str(body["id"])
        raise _send_error(status, body, retry_after)

    def _list_guilds(self, token: str) -> list[tuple[str, str]]:
        status, body, retry_after = self._read_get(f"/users/@me/guilds?limit={MAX_GUILDS}", token)
        if status != 200 or not isinstance(body, list):
            raise _send_error(status, body, retry_after)
        guilds = [(str(g["id"]), str(g.get("name") or g["id"])) for g in body if isinstance(g, Mapping) and "id" in g]
        guilds.sort(key=lambda item: item[1].lower())
        return guilds

    def _guild_channels(self, token: str, guild_id: str, guild_name: str) -> list[ChatInfo]:
        status, body, retry_after = self._read_get(f"/guilds/{guild_id}/channels", token)
        if status in (403, 404):
            return []
        if status != 200 or not isinstance(body, list):
            raise _send_error(status, body, retry_after)
        visible = [ch for ch in body if isinstance(ch, Mapping) and ch.get("type") in TEXT_CHANNEL_TYPES and "id" in ch]
        visible.sort(key=lambda ch: int(ch.get("position") or 0))
        return [
            ChatInfo(id=str(ch["id"]), title=f"{guild_name} / #{ch.get('name') or ch['id']}", kind="channel")
            for ch in visible
        ]

    def _read_get(self, path: str, token: str) -> tuple[int, Any, int | None]:
        try:
            return self._request("GET", path, token, timeout=CHECK_TIMEOUT_SECONDS)
        except (httpx.HTTPError, OutboundRefusedError, ValueError) as error:
            raise ChannelSendError("temporary", UNREACHABLE) from error

    def _send_post(
        self, path: str, token: str, payload: Mapping[str, Any], file: OutgoingFile | None = None
    ) -> tuple[int, Any, int | None]:
        try:
            if file is not None:
                form = {"files": {"files[0]": (file.name, file.data)}, "data": {"payload_json": json.dumps(payload)}}
                return self._request("POST", path, token, body=form, timeout=UPLOAD_TIMEOUT_SECONDS)
            return self._request("POST", path, token, body={"json": dict(payload)}, timeout=SEND_TIMEOUT_SECONDS)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.HTTPStatusError, OutboundRefusedError) as error:
            raise ChannelSendError("temporary", UNREACHABLE) from error
        except (httpx.HTTPError, ValueError) as error:
            raise ChannelSendError("unknown", UNKNOWN) from error

    def _request(
        self,
        method: str,
        path: str,
        token: str,
        *,
        timeout: float,
        body: Mapping[str, Any] | None = None,
    ) -> tuple[int, Any, int | None]:
        """One Discord REST API call returning `(status, decoded_json, retry_after_seconds)`.

        `body` is how httpx takes it, as `json` or as `data` and `files`.

        Raises `httpx.HTTPError` for 5xx or transport errors, `ValueError` for non-JSON responses.
        """
        if not TOKEN_PATTERN.match(token):
            return 401, {"code": 0, "message": "401: Unauthorized"}, None
        headers = {"Authorization": f"Bot {token}", "User-Agent": USER_AGENT}
        with self._outbound.client() as client:
            response = client.request(method, f"{API_BASE}{path}", headers=headers, timeout=timeout, **(body or {}))
        if response.status_code >= 500:
            raise httpx.HTTPStatusError("Discord error", request=response.request, response=response)
        if response.status_code == 204 or not response.content:
            return response.status_code, None, None
        answer = response.json()
        retry_after = _parse_retry_after(answer, response.headers.get("Retry-After"))
        return response.status_code, answer, retry_after


def _content(text: str, *, everyone: bool = False) -> dict[str, Any]:
    """Text that notifies the people it names. Discord also notifies `@everyone` and roles unless told not to."""
    parse = ["users", "roles", "everyone"] if everyone else ["users"]
    return {"content": text, "allowed_mentions": {"parse": parse}}


def _payload(message: OutgoingMessage) -> dict[str, Any]:
    payload = _content(message.text, everyone=message.mention_everyone) if message.text or not message.file else {}
    if message.silent:
        payload["flags"] = SUPPRESS_NOTIFICATIONS
    if message.buttons:
        payload["components"] = _links(message.buttons)
    return payload


def _links(rows: Sequence[Sequence[LinkButton | ValueButton]]) -> list[dict[str, Any]]:
    return [
        {
            "type": COMPONENT_ACTION_ROW,
            "components": [
                {"type": COMPONENT_BUTTON, "label": button.label[:MAX_BUTTON_LABEL], **_action(button)}
                for button in row
            ],
        }
        for row in rows
    ]


def _action(button: LinkButton | ValueButton) -> dict[str, Any]:
    if isinstance(button, ValueButton):
        return {"style": BUTTON_STYLE_SECONDARY, "custom_id": button.data}
    return {"style": BUTTON_STYLE_LINK, "url": button.url}


def _parse_retry_after(body: Any, header: str | None) -> int | None:
    raw = body.get("retry_after") if isinstance(body, Mapping) else None
    candidate = raw if raw is not None else header
    if candidate is None:
        return None
    try:
        seconds = float(candidate)
    except (TypeError, ValueError):
        return None
    return max(1, math.ceil(seconds))


def _send_error(status: int, body: Any, retry_after: int | None) -> ChannelSendError:
    if status == 429:
        return ChannelSendError("temporary", "Discord asked to slow down.", retry_after)
    if status == 401:
        return ChannelSendError("credentials", REVOKED)
    code = body.get("code") if isinstance(body, Mapping) else None
    if code == 50007:
        return ChannelSendError("refused", CANNOT_DM)
    if code in (50001, 50013) or status == 403:
        return ChannelSendError("refused", NO_PERMISSION)
    if code == 10003 or status == 404:
        return ChannelSendError("refused", NO_CHANNEL)
    detail = body.get("message") if isinstance(body, Mapping) else None
    return ChannelSendError("refused", f"Discord refused the message: {detail or status}.")


def _escape_markdown(text: str) -> str:
    escaped = MARKDOWN_SPECIALS.sub(r"\\\1", text)
    return QUOTE_PREFIX.sub(lambda m: "".join(r"\>" for _ in m.group(1)), escaped)


def _best_cut(text: str, budget: int, after: int = 0) -> int:
    """The last separator past `after` within `budget`, or `budget` when there is none."""
    for sep in ("\n\n", "\n", " "):
        pos = text.rfind(sep, 0, budget + 1)
        if pos > after:
            return pos
    return budget


def _split_plain(text: str, limit: int) -> list[str]:
    parts: list[str] = []
    remaining = text
    while len(remaining) > limit:
        cut = _best_cut(remaining, limit)
        cut = _avoid_dangling_escape(remaining, cut)
        parts.append(remaining[:cut].rstrip("\n"))
        remaining = remaining[cut:].lstrip("\n")
    if remaining or not parts:
        parts.append(remaining)
    return parts


def _avoid_dangling_escape(text: str, cut: int) -> int:
    backslashes = 0
    idx = cut - 1
    while idx >= 0 and text[idx] == "\\":
        backslashes += 1
        idx -= 1
    return cut - 1 if backslashes % 2 == 1 and cut > 1 else cut


def _split_markdown(text: str, limit: int) -> list[str]:
    parts: list[str] = []
    remaining = text
    while len(remaining) > limit:
        chunk, cut, fence = _take_markdown_chunk(remaining, limit)
        parts.append(chunk)
        rest = remaining[cut:].lstrip("\n")
        if fence is not None and rest:
            header = f"{fence[0]}{fence[1]}\n"
            remaining = f"{header}{rest}" if len(header) < limit - 8 else rest
        else:
            remaining = rest
    if remaining or not parts:
        parts.append(remaining)
    return parts


def _take_markdown_chunk(text: str, limit: int) -> tuple[str, int, tuple[str, str] | None]:
    # A cut right after an opening fence would keep only the fence, and the reopened remainder would never shrink.
    first_line = text.split("\n", 1)[0]
    header = len(first_line) if FENCE_PATTERN.match(first_line) else 0
    cut = _best_cut(text, limit, header)
    chunk = text[:cut].rstrip("\n")
    fence = _track_fence(chunk)
    if fence is None:
        return chunk, cut, None
    close_marker = f"\n{fence[0]}"
    if len(chunk) + len(close_marker) > limit:
        cut = _best_cut(text, max(1, limit - len(close_marker)), header)
        chunk = text[:cut].rstrip("\n")
        fence = _track_fence(chunk)
        if fence is None:
            return chunk, cut, None
    return f"{chunk}\n{fence[0]}", cut, fence


def _track_fence(chunk: str) -> tuple[str, str] | None:
    fence: tuple[str, str] | None = None
    for line in chunk.splitlines():
        match = FENCE_PATTERN.match(line.strip())
        if match is None:
            continue
        ticks, lang = match.group(1), match.group(2)
        if fence is None:
            fence = (ticks, lang)
        elif not lang.strip() and len(ticks) >= len(fence[0]):
            fence = None
    return fence


COMPONENT_ACTION_ROW = 1
COMPONENT_BUTTON = 2
BUTTON_STYLE_LINK = 5
SUPPRESS_NOTIFICATIONS = 1 << 12
BUTTON_STYLE_SECONDARY = 2
BUTTON_STYLE_SUCCESS = 3
BUTTONS_PER_ROW = 5
MAX_BUTTON_LABEL = 80
MAX_CUSTOM_ID = 100


def _button_rows(
    buttons: Sequence[ChannelButton], *, disabled: bool = False, chosen_id: str | None = None
) -> list[dict[str, Any]]:
    """Discord ActionRow components: at most `BUTTONS_PER_ROW` buttons per row."""
    rows: list[dict[str, Any]] = []
    for i in range(0, len(buttons), BUTTONS_PER_ROW):
        row_buttons = []
        for btn in buttons[i : i + BUTTONS_PER_ROW]:
            is_chosen = chosen_id is not None and btn.id == chosen_id
            label = f"✓ {btn.label}" if is_chosen and not btn.label.startswith("✓ ") else btn.label
            row_buttons.append(
                {
                    "type": COMPONENT_BUTTON,
                    "style": BUTTON_STYLE_SUCCESS if is_chosen else BUTTON_STYLE_SECONDARY,
                    "label": label[:MAX_BUTTON_LABEL],
                    "custom_id": btn.id[:MAX_CUSTOM_ID],
                    "disabled": disabled,
                }
            )
        rows.append({"type": COMPONENT_ACTION_ROW, "components": row_buttons})
    return rows
