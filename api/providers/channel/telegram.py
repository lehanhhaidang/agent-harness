"""Telegram bots through the Bot API (spec P4-08).

The token is part of every Bot API URL, so no error message or log line may include a request URL.
"""

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any, Literal, cast

import httpx
import telegramify_markdown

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

API_BASE = "https://api.telegram.org"
CHECK_TIMEOUT_SECONDS = 10.0
SEND_TIMEOUT_SECONDS = 20.0
UPLOAD_TIMEOUT_SECONDS = 120.0
MAX_LENGTH = 4096
MAX_CAPTION = 1024
MAX_LABEL = 64
TOKEN_PATTERN = re.compile(r"^\d{5,20}:[A-Za-z0-9_-]{30,64}$")
REFUSED = "Telegram does not accept this bot token. Copy it again from @BotFather."
UNREACHABLE = "Telegram could not be reached. Try again in a moment."
REVOKED = "Telegram no longer accepts this bot token. Paste a new one on Connections."
UNKNOWN = "Telegram did not answer in time, so the message may or may not have been sent."
NOT_STARTED = "The bot cannot write to this chat: the person has not started it, or blocked it."
NO_CHAT = "This chat does not exist, or the bot was never in it. Check the chat id or @channel name."
NOT_ADMIN = "The bot cannot post here: add it to the channel or group as an admin."
WEBHOOK_SET = "This bot receives messages through a webhook, so its chats cannot be listed. Type the chat id instead."
NO_TEXT = "no text in the message"
NOT_MODIFIED = "message is not modified"
CHAT_KINDS = {"private": "private", "group": "group", "supergroup": "group", "channel": "channel"}

ALLOWED_UPDATES = ["message", "callback_query"]
POLL_HTTP_SLACK_SECONDS = 10

MANIFEST = ChannelPluginManifest(
    name="telegram",
    label="Telegram",
    description="A Telegram bot, created with @BotFather.",
    credential_schema=(
        FormField(
            name="bot_token",
            label="Bot token",
            type=FieldType.SECRET,
            required=True,
            placeholder="123456789:AA...",
            help="From @BotFather: /newbot, or /token for an existing bot.",
        ),
    ),
    max_message_length=MAX_LENGTH,
    max_caption_length=MAX_CAPTION,
    buttons=True,
    receive_modes=(ChannelReceiveMode.WEBHOOK, ChannelReceiveMode.POLLING),
)


class TelegramChannelPlugin:
    def __init__(self, outbound: OutboundHttp) -> None:
        self._outbound = outbound

    @property
    def manifest(self) -> ChannelPluginManifest:
        return MANIFEST

    def check(self, credentials: CredentialValues) -> ChannelCheck:
        token = credentials.get("bot_token", "")
        if not TOKEN_PATTERN.match(token):
            return ChannelCheck(ok=False, error_kind=ChannelErrorKind.INVALID_CREDENTIALS, message=REFUSED)
        try:
            status, body = self._post(token, "getMe", {}, CHECK_TIMEOUT_SECONDS)
        except (httpx.HTTPError, OutboundRefusedError, ValueError):
            return ChannelCheck(ok=False, error_kind=ChannelErrorKind.UNAVAILABLE, message=UNREACHABLE)
        if not body.get("ok"):
            if status in (401, 404):
                return ChannelCheck(ok=False, error_kind=ChannelErrorKind.INVALID_CREDENTIALS, message=REFUSED)
            return ChannelCheck(ok=False, error_kind=ChannelErrorKind.UNAVAILABLE, message=UNREACHABLE)
        bot = body.get("result") or {}
        if not bot.get("is_bot") or "id" not in bot:
            return ChannelCheck(ok=False, error_kind=ChannelErrorKind.INVALID_CREDENTIALS, message=REFUSED)
        account = ChannelAccount(id=str(bot["id"]), name=str(bot.get("first_name") or ""), username=bot.get("username"))
        return ChannelCheck(ok=True, account=account)

    def prepare(self, text: str, *, markdown: bool) -> list[OutgoingMessage]:
        """Markdown becomes plain text plus entities (no escaping, so model output cannot break it), split along
        line breaks within 4096 UTF-16 units. Text the converter cannot read is sent plain."""
        plain, entities = text, []
        if markdown:
            try:
                plain, entities = telegramify_markdown.convert(text)
            except Exception:  # noqa: BLE001 - any converter failure falls back to plain text (spec P4-08, answer 4)
                plain, entities = text, []
        return [
            OutgoingMessage(text=part, formatting=tuple(e.to_dict() for e in part_entities))
            for part, part_entities in telegramify_markdown.split_entities(plain, entities, MAX_LENGTH)
        ]

    def send(self, credentials: CredentialValues, chat: str, message: OutgoingMessage) -> str:
        token = credentials.get("bot_token", "")
        body_name, entities_name = ("caption", "caption_entities") if message.file else ("text", "entities")
        payload: dict[str, Any] = {"chat_id": chat.strip()}
        if message.text or message.file is None:
            payload[body_name] = message.text
        if message.formatting:
            payload[entities_name] = list(message.formatting)
        if message.buttons:
            payload["reply_markup"] = _keyboard(message.buttons)
        if message.silent:
            payload["disable_notification"] = True
        status, body = self._send(token, payload, message.file)
        if not body.get("ok") and message.formatting and _bad_formatting(body):
            payload.pop(entities_name)
            status, body = self._send(token, payload, message.file)
        if body.get("ok"):
            return str((body.get("result") or {}).get("message_id", ""))
        raise _send_error(status, body)

    def replace_text(self, credentials: CredentialValues, chat: str, message_id: str, message: OutgoingMessage) -> None:
        token = credentials.get("bot_token", "")
        payload: dict[str, Any] = {
            "chat_id": chat.strip(),
            "message_id": int(message_id) if message_id.isdecimal() else message_id,
            "text": message.text,
        }
        if message.formatting:
            payload["entities"] = list(message.formatting)
        if message.buttons:
            payload["reply_markup"] = _keyboard(message.buttons)
        status, body = self._edit(token, "editMessageText", payload)
        if NO_TEXT in _description(body):  # a picture or a file: what it says is its caption
            renamed = {"text": "caption", "entities": "caption_entities"}
            payload = {renamed.get(name, name): value for name, value in payload.items()}
            status, body = self._edit(token, "editMessageCaption", payload)
        if not body.get("ok") and NOT_MODIFIED not in _description(body):
            raise _send_error(status, body)

    def _edit(self, token: str, method: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        """One edit; formatting Telegram refuses is left out."""
        try:
            status, body = self._post(token, method, payload, SEND_TIMEOUT_SECONDS)
            if _bad_formatting(body):
                plain = {name: value for name, value in payload.items() if "entities" not in name}
                status, body = self._post(token, method, plain, SEND_TIMEOUT_SECONDS)
        except (httpx.HTTPError, OutboundRefusedError, ValueError) as error:
            raise ChannelSendError("temporary", UNREACHABLE) from error
        return status, body

    def recent_chats(self, credentials: CredentialValues) -> list[ChatInfo]:
        token = credentials.get("bot_token", "")
        try:
            status, body = self._post(token, "getUpdates", {"timeout": 0}, CHECK_TIMEOUT_SECONDS)
        except (httpx.HTTPError, OutboundRefusedError, ValueError) as error:
            raise ChannelSendError("temporary", UNREACHABLE) from error
        if status == 409:
            raise ChannelSendError("refused", WEBHOOK_SET)
        if not body.get("ok"):
            raise _send_error(status, body)
        chats: dict[str, ChatInfo] = {}
        for update in reversed(body.get("result") or []):
            chat = _chat_of(update)
            if chat is not None and chat.id not in chats:
                chats[chat.id] = chat
        return list(chats.values())

    def send_buttons(
        self, credentials: CredentialValues, chat: str, message: OutgoingMessage, buttons: Sequence[ChannelButton]
    ) -> str:
        token = credentials.get("bot_token", "")
        keyboard = [[{"text": b.label[:64], "callback_data": b.id[:64]}] for b in buttons]
        payload: dict[str, Any] = {
            "chat_id": chat.strip(),
            "text": message.text,
            "reply_markup": {"inline_keyboard": keyboard},
        }
        if message.formatting:
            payload["entities"] = list(message.formatting)
        status, body = self._send(token, payload)
        if not body.get("ok") and message.formatting and _bad_formatting(body):
            payload.pop("entities")
            status, body = self._send(token, payload)
        if body.get("ok"):
            return str((body.get("result") or {}).get("message_id", ""))
        raise _send_error(status, body)

    def edit_message(self, credentials: CredentialValues, edit: MessageEdit) -> None:
        token = credentials.get("bot_token", "")
        chosen = next((b.label for b in edit.buttons if b.id == edit.chosen_id), None)
        body_text = f"{edit.text}\n\n✓ {chosen}" if chosen else edit.text
        payload: dict[str, Any] = {
            "chat_id": edit.chat.strip(),
            "message_id": int(edit.message_id) if edit.message_id.isdigit() else edit.message_id,
            "text": body_text[:MAX_LENGTH],
            "reply_markup": {"inline_keyboard": []},
        }
        try:
            self._post(token, "editMessageText", payload, CHECK_TIMEOUT_SECONDS)
        except (httpx.HTTPError, OutboundRefusedError, ValueError):
            return

    def send_typing(self, credentials: CredentialValues, chat: str) -> None:
        token = credentials.get("bot_token", "")
        try:
            self._post(token, "sendChatAction", {"chat_id": chat.strip(), "action": "typing"}, CHECK_TIMEOUT_SECONDS)
        except (httpx.HTTPError, OutboundRefusedError, ValueError):
            return

    def connect_webhook(self, credentials: CredentialValues, url: str, secret_token: str) -> None:
        token = credentials.get("bot_token", "")
        payload = {
            "url": url,
            "secret_token": secret_token,
            "allowed_updates": ALLOWED_UPDATES,
        }
        try:
            status, body = self._post(token, "setWebhook", payload, CHECK_TIMEOUT_SECONDS)
        except (httpx.HTTPError, OutboundRefusedError, ValueError) as error:
            raise ChannelSendError("temporary", UNREACHABLE) from error
        if not body.get("ok"):
            raise _send_error(status, body)

    def disconnect_webhook(self, credentials: CredentialValues) -> None:
        token = credentials.get("bot_token", "")
        try:
            status, body = self._post(token, "deleteWebhook", {}, CHECK_TIMEOUT_SECONDS)
        except (httpx.HTTPError, OutboundRefusedError, ValueError) as error:
            raise ChannelSendError("temporary", UNREACHABLE) from error
        if not body.get("ok"):
            raise _send_error(status, body)

    def poll_updates(self, credentials: CredentialValues, *, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        token = credentials.get("bot_token", "")
        payload: dict[str, Any] = {"timeout": timeout, "allowed_updates": ALLOWED_UPDATES}
        if offset is not None:
            payload["offset"] = offset
        try:
            status, body = self._post(token, "getUpdates", payload, float(timeout + POLL_HTTP_SLACK_SECONDS))
        except (httpx.HTTPError, OutboundRefusedError, ValueError) as error:
            raise ChannelSendError("temporary", UNREACHABLE) from error
        if status == 409:
            raise ChannelSendError("refused", WEBHOOK_SET)
        if not body.get("ok"):
            raise _send_error(status, body)
        result = body.get("result")
        return [u for u in result if isinstance(u, dict)] if isinstance(result, list) else []

    def answer_callback(self, credentials: CredentialValues, callback_id: str, text: str | None = None) -> None:
        token = credentials.get("bot_token", "")
        payload: dict[str, Any] = {"callback_query_id": callback_id}
        if text:
            payload["text"] = text[:200]
        try:
            self._post(token, "answerCallbackQuery", payload, CHECK_TIMEOUT_SECONDS)
        except (httpx.HTTPError, OutboundRefusedError, ValueError):
            return

    def parse_update(self, update: Mapping[str, Any]) -> InboundMessage | InboundButtonPress | None:
        if "update_id" not in update:
            return None
        update_id = str(update["update_id"])
        callback = update.get("callback_query")
        if isinstance(callback, Mapping):
            return _parse_callback(update_id, callback)
        message = update.get("message")
        if isinstance(message, Mapping):
            return _parse_message(update_id, message)
        return None

    def _send(
        self, token: str, payload: Mapping[str, Any], file: OutgoingFile | None = None
    ) -> tuple[int, dict[str, Any]]:
        try:
            if file is not None:
                return self._post(
                    token, "sendPhoto" if file.as_photo else "sendDocument", payload, UPLOAD_TIMEOUT_SECONDS, file
                )
            return self._post(token, "sendMessage", payload, SEND_TIMEOUT_SECONDS)
        except (httpx.ConnectError, httpx.ConnectTimeout, OutboundRefusedError) as error:
            raise ChannelSendError("temporary", UNREACHABLE) from error
        except (httpx.HTTPError, ValueError) as error:
            raise ChannelSendError("unknown", UNKNOWN) from error

    def _post(
        self, token: str, method: str, payload: Mapping[str, Any], timeout: float, file: OutgoingFile | None = None
    ) -> tuple[int, dict[str, Any]]:
        """One Bot API call: the status and the JSON body, also for errors (Telegram answers `ok: false`).

        Raises `httpx.HTTPError` for a 5xx answer or no answer, `ValueError` for a body that is not an object."""
        if not TOKEN_PATTERN.match(token):
            return 401, {"ok": False, "error_code": 401}
        url = f"{API_BASE}/bot{token}/{method}"
        with self._outbound.client() as client:
            if file is None:
                response = client.post(url, json=dict(payload), timeout=timeout)
            else:
                # Form fields hold objects as JSON.
                data = {k: v if isinstance(v, str) else json.dumps(v) for k, v in payload.items()}
                part = "photo" if file.as_photo else "document"
                response = client.post(url, data=data, files={part: (file.name, file.data)}, timeout=timeout)
        if response.status_code >= 500:
            raise httpx.HTTPStatusError("Telegram error", request=response.request, response=response)
        body = response.json()
        if not isinstance(body, dict):
            raise ValueError("Telegram answered with something other than an object")
        return response.status_code, body


def _keyboard(rows: Sequence[Sequence[LinkButton | ValueButton]]) -> dict[str, Any]:
    return {"inline_keyboard": [[_key(button) for button in row] for row in rows]}


def _key(button: LinkButton | ValueButton) -> dict[str, str]:
    does = {"callback_data": button.data} if isinstance(button, ValueButton) else {"url": button.url}
    return {"text": button.label[:MAX_LABEL], **does}


def _description(body: Mapping[str, Any]) -> str:
    return str(body.get("description", "")).lower()


def _bad_formatting(body: Mapping[str, Any]) -> bool:
    return body.get("error_code") == 400 and "entit" in _description(body)


REFUSALS = (
    ("blocked", NOT_STARTED),
    ("deactivated", NOT_STARTED),
    ("initiate", NOT_STARTED),
    ("chat not found", NO_CHAT),
    ("rights", NOT_ADMIN),
    ("not enough", NOT_ADMIN),
    ("not a member", NOT_ADMIN),
)
"""Telegram's error descriptions, matched in lower case, and what to tell the admin."""


def _send_error(status: int, body: Mapping[str, Any]) -> ChannelSendError:
    if status == 429:
        retry_after = (body.get("parameters") or {}).get("retry_after")
        return ChannelSendError("temporary", "Telegram asked to slow down.", int(retry_after or 0) or None)
    if status in (401, 404):
        return ChannelSendError("credentials", REVOKED)
    description = _description(body)
    for fragment, message in REFUSALS:
        if fragment in description:
            return ChannelSendError("refused", message)
    if status == 403:
        return ChannelSendError("refused", NOT_ADMIN)
    return ChannelSendError("refused", f"Telegram refused the message: {body.get('description') or status}.")


def _chat_of(update: Mapping[str, Any]) -> ChatInfo | None:
    for key in ("message", "edited_message", "channel_post", "my_chat_member", "chat_member"):
        holder = update.get(key)
        if isinstance(holder, Mapping) and isinstance(holder.get("chat"), Mapping):
            chat = holder["chat"]
            kind = CHAT_KINDS.get(str(chat.get("type")))
            if kind is None or "id" not in chat:
                return None
            names = (chat.get("title"), chat.get("first_name"), chat.get("last_name"))
            title = " ".join(str(n) for n in names if n) or str(chat["id"])
            kinds = cast(Literal["private", "group", "channel"], kind)
            return ChatInfo(id=str(chat["id"]), title=title, kind=kinds, username=chat.get("username"))
    return None


def _person_name(user: Mapping[str, Any]) -> str:
    parts = (user.get("first_name"), user.get("last_name"))
    return " ".join(str(p) for p in parts if p) or str(user.get("username") or user.get("id") or "")


def _parse_message(update_id: str, message: Mapping[str, Any]) -> InboundMessage | None:
    chat = message.get("chat")
    sender = message.get("from")
    if not isinstance(chat, Mapping) or not isinstance(sender, Mapping) or sender.get("is_bot"):
        return None
    kind = CHAT_KINDS.get(str(chat.get("type")))
    if kind is None or "id" not in chat or "id" not in sender:
        return None
    title_parts = (chat.get("title"), chat.get("first_name"), chat.get("last_name"))
    title = " ".join(str(p) for p in title_parts if p) or str(chat["id"])
    raw_text = message.get("text")
    text = raw_text if isinstance(raw_text, str) else None
    return InboundMessage(
        update_id=update_id,
        chat_id=str(chat["id"]),
        chat_kind=cast(Literal["private", "group", "channel"], kind),
        chat_title=title,
        sender_id=str(sender["id"]),
        sender_name=_person_name(sender),
        sender_username=str(sender["username"]) if sender.get("username") else None,
        text=text,
    )


def _parse_callback(update_id: str, callback: Mapping[str, Any]) -> InboundButtonPress | None:
    sender = callback.get("from")
    message = callback.get("message")
    data = callback.get("data")
    if not isinstance(sender, Mapping) or not isinstance(message, Mapping) or not isinstance(data, str):
        return None
    chat = message.get("chat")
    if not isinstance(chat, Mapping) or "id" not in chat or "id" not in sender or "message_id" not in message:
        return None
    return InboundButtonPress(
        update_id=update_id,
        chat_id=str(chat["id"]),
        message_id=str(message["message_id"]),
        sender_id=str(sender["id"]),
        sender_name=_person_name(sender),
        sender_username=str(sender["username"]) if sender.get("username") else None,
        callback_data=data,
        callback_id=str(callback["id"]) if "id" in callback else None,
        chat_kind="private" if chat.get("type", "private") == "private" else "group",
    )
