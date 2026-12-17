"""Telegram bots through the Bot API (spec P4-08).

The token is part of every Bot API URL, so no error message or log line may include a request URL.
"""

import re
from typing import Any

import httpx

from enums.channels import ChannelErrorKind
from enums.providers import FieldType
from libs.outbound_http import OutboundHttp, OutboundRefusedError
from services.channels.contracts import ChannelAccount, ChannelCheck, ChannelPluginManifest
from services.providers.contracts import CredentialValues, FormField

API_BASE = "https://api.telegram.org"
CHECK_TIMEOUT_SECONDS = 10.0
TOKEN_PATTERN = re.compile(r"^\d{5,20}:[A-Za-z0-9_-]{30,64}$")
REFUSED = "Telegram does not accept this bot token. Copy it again from @BotFather."
UNREACHABLE = "Telegram could not be reached. Try again in a moment."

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
    max_message_length=4096,
    buttons=True,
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
            body = self._call(token, "getMe")
        except (httpx.HTTPError, OutboundRefusedError, ValueError):
            return ChannelCheck(ok=False, error_kind=ChannelErrorKind.UNAVAILABLE, message=UNREACHABLE)
        if not body.get("ok"):
            if body.get("error_code") in (401, 404):
                return ChannelCheck(ok=False, error_kind=ChannelErrorKind.INVALID_CREDENTIALS, message=REFUSED)
            return ChannelCheck(ok=False, error_kind=ChannelErrorKind.UNAVAILABLE, message=UNREACHABLE)
        bot = body.get("result") or {}
        if not bot.get("is_bot") or "id" not in bot:
            return ChannelCheck(ok=False, error_kind=ChannelErrorKind.INVALID_CREDENTIALS, message=REFUSED)
        account = ChannelAccount(id=str(bot["id"]), name=str(bot.get("first_name") or ""), username=bot.get("username"))
        return ChannelCheck(ok=True, account=account)

    def _call(self, token: str, method: str) -> dict[str, Any]:
        """One Bot API call; the JSON body, also for errors (Telegram answers `ok: false` with a code)."""
        with self._outbound.client() as client:
            response = client.post(f"{API_BASE}/bot{token}/{method}", timeout=CHECK_TIMEOUT_SECONDS)
        if response.status_code >= 500:
            raise httpx.HTTPStatusError("Telegram error", request=response.request, response=response)
        body = response.json()
        if not isinstance(body, dict):
            raise ValueError("Telegram answered with something other than an object")
        return body
