"""Email tool: send a plain-text email through the admin's SMTP server (spec P3-02, item 12).

The SMTP host is the admin's, so the connection goes through `OutboundHttp.open_socket`: the
name is resolved once, internal addresses are refused unless the operator allowed the network,
and only the operator's mail ports are reached. The admin limits recipients per app with
`allowed_recipient_domains` and `max_recipients`. The tool is destructive by hint, so step 6
suggests approval for it.
"""

import hashlib
import smtplib
import socket
import ssl
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from enum import StrEnum
from typing import Any

from pydantic import EmailStr, Field

from enums.providers import FieldType, ProviderErrorKind
from enums.tools import ToolErrorCode
from libs.outbound_http import OutboundRefusedError, OutboundSockets
from providers.tool.base import NativeToolPlugin, ToolArguments, failure_outcome, parse_arguments, schema_of
from services.chat.contracts import ToolOutcome
from services.providers.contracts import ConnectionCheck, CredentialValues, FormField
from services.tools.contracts import ToolHints, ToolInvocation, ToolPluginManifest, ToolSpec

SMTP_TIMEOUT_SECONDS = 20.0
DEFAULT_PORT = "587"
DEFAULT_MAX_RECIPIENTS = 5
MAX_BODY_CHARS = 20_000


class Security(StrEnum):
    STARTTLS = "starttls"
    SSL = "ssl"
    NONE = "none"


@dataclass(frozen=True, slots=True)
class SmtpServer:
    host: str
    port: int
    security: "Security"
    username: str
    password: str

    @classmethod
    def from_credentials(cls, credentials: CredentialValues) -> "SmtpServer":
        return cls(
            host=credentials.get("host", "").strip(),
            port=int(float(credentials.get("port") or DEFAULT_PORT)),
            security=Security(credentials.get("security") or Security.STARTTLS),
            username=credentials.get("username", ""),
            password=credentials.get("password", ""),
        )


class SendEmailArgs(ToolArguments):
    to: list[EmailStr] = Field(min_length=1, max_length=50, description="Recipient addresses.")
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=MAX_BODY_CHARS, description="Plain text.")


MANIFEST = ToolPluginManifest(
    name="email",
    label="Email",
    description="Send plain-text email through your SMTP server.",
    credential_schema=(
        FormField(
            name="host",
            label="SMTP host",
            type=FieldType.TEXT,
            required=True,
            placeholder="smtp.example.com",
            is_address=True,
        ),
        FormField(
            name="port", label="Port", type=FieldType.NUMBER, required=True, default=DEFAULT_PORT, is_address=True
        ),
        FormField(
            name="security",
            label="Security",
            type=FieldType.SELECT,
            required=True,
            default=Security.STARTTLS,
            options=(Security.STARTTLS, Security.SSL, Security.NONE),
            help="starttls for port 587, ssl for port 465.",
            is_address=True,
        ),
        FormField(name="username", label="User name", type=FieldType.TEXT),
        FormField(name="password", label="Password", type=FieldType.SECRET),
        FormField(
            name="from_address", label="From address", type=FieldType.TEXT, required=True, placeholder="bot@example.com"
        ),
        FormField(name="from_name", label="From name", type=FieldType.TEXT, placeholder="Support bot"),
    ),
    tools=(
        ToolSpec(
            name="send_email",
            label="Send email",
            description="Sends a plain-text email to one or more recipients.",
            model_description="Send a plain-text email. Only send what the user asked for, to the recipients they "
            "named. Some recipient domains may be refused.",
            parameters=schema_of(SendEmailArgs),
            settings_schema=(
                FormField(
                    name="allowed_recipient_domains",
                    label="Allowed recipient domains",
                    type=FieldType.TEXT,
                    placeholder="example.com, example.org",
                    help="When set, every recipient must be in one of these domains.",
                ),
                FormField(
                    name="max_recipients",
                    label="Most recipients per email",
                    type=FieldType.NUMBER,
                    default=str(DEFAULT_MAX_RECIPIENTS),
                ),
            ),
            hints=ToolHints(destructive=True),
        ),
    ),
)

type SmtpConnect = Callable[[SmtpServer], smtplib.SMTP]


class _GuardedSMTP(smtplib.SMTP):
    """`smtplib.SMTP` whose connection comes from the guarded socket factory."""

    def __init__(self, open_socket: Callable[[str, int, float], socket.socket], wrap: ssl.SSLContext | None) -> None:
        self._open_socket = open_socket
        self._wrap = wrap
        super().__init__(timeout=SMTP_TIMEOUT_SECONDS)

    def _get_socket(self, host: str, port: int, timeout: float) -> Any:
        raw = self._open_socket(host, port, timeout)
        if self._wrap is None:
            return raw
        return self._wrap.wrap_socket(raw, server_hostname=host)


def guarded_connect(outbound: OutboundSockets) -> SmtpConnect:
    """Connect, secure, and log in to the admin's SMTP server through the guarded socket."""

    def connect(server: SmtpServer) -> smtplib.SMTP:
        context = ssl.create_default_context()
        client = _GuardedSMTP(outbound.open_socket, context if server.security == Security.SSL else None)
        client.connect(server.host, server.port)
        if server.security == Security.STARTTLS:
            client.starttls(context=context)
        if server.username:
            client.login(server.username, server.password)
        return client

    return connect


class EmailToolPlugin(NativeToolPlugin):
    def __init__(self, connect: SmtpConnect) -> None:
        super().__init__(MANIFEST, {"send_email": self._send})
        self._connect = connect

    def check_connection(self, credentials: CredentialValues) -> ConnectionCheck:
        try:
            client = self._connect(SmtpServer.from_credentials(credentials))
            client.quit()
        except (smtplib.SMTPException, OSError, OutboundRefusedError, ValueError) as error:
            outcome = _smtp_failure(error)
            kind = {
                ToolErrorCode.UPSTREAM_AUTHENTICATION: ProviderErrorKind.AUTH,
                ToolErrorCode.BLOCKED_ADDRESS: ProviderErrorKind.BLOCKED_ADDRESS,
            }.get(ToolErrorCode(outcome.error_code or ""), ProviderErrorKind.UNAVAILABLE)
            return ConnectionCheck(ok=False, error_kind=kind, message=outcome.text)
        return ConnectionCheck(ok=True)

    def _send(self, invocation: ToolInvocation) -> ToolOutcome:
        args = parse_arguments(SendEmailArgs, invocation.call.arguments)
        if isinstance(args, ToolOutcome):
            return args
        refused = _recipient_problem(args.to, invocation.settings)
        if refused is not None:
            return refused
        message = _message(args, invocation.credentials, invocation.call.idempotency_key)
        try:
            client = self._connect(SmtpServer.from_credentials(invocation.credentials))
            try:
                rejected = client.send_message(message)
            finally:
                client.quit()
        except (smtplib.SMTPException, OSError, OutboundRefusedError, ValueError) as error:
            return _smtp_failure(error)
        accepted = [address for address in args.to if address not in rejected]
        return ToolOutcome.ok(f"Sent to {', '.join(accepted)}. Message id: {message['Message-ID']}")


def _recipient_problem(recipients: list[str], settings: Mapping[str, str]) -> ToolOutcome | None:
    limit = int(float(settings.get("max_recipients") or DEFAULT_MAX_RECIPIENTS))
    if len(recipients) > limit:
        return ToolOutcome.error(ToolErrorCode.RECIPIENT_NOT_ALLOWED, f"At most {limit} recipients are allowed.")
    domains = {d.strip().lower().lstrip("@") for d in settings.get("allowed_recipient_domains", "").split(",")}
    domains.discard("")
    if not domains:
        return None
    outside = [r for r in recipients if r.rsplit("@", 1)[-1].lower() not in domains]
    if outside:
        return ToolOutcome.error(
            ToolErrorCode.RECIPIENT_NOT_ALLOWED, f"These recipients are not in an allowed domain: {', '.join(outside)}."
        )
    return None


def _message(args: SendEmailArgs, credentials: CredentialValues, key: str | None) -> EmailMessage:
    """With a key, the same call always gets the same Message-ID, so a mail server can spot a duplicate."""
    sender = credentials.get("from_address", "")
    message = EmailMessage()
    message["From"] = formataddr((credentials.get("from_name", ""), sender))
    message["To"] = ", ".join(args.to)
    message["Subject"] = args.subject
    domain = sender.rsplit("@", 1)[-1] or None
    stable = f"<{hashlib.sha256(key.encode()).hexdigest()[:40]}@{domain or 'localhost'}>" if key else None
    message["Message-ID"] = stable or make_msgid(domain=domain)
    message.set_content(args.body)
    return message


def _smtp_failure(error: Exception) -> ToolOutcome:
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return ToolOutcome.error(ToolErrorCode.UPSTREAM_AUTHENTICATION, "The SMTP server refused the login.")
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        refused = ", ".join(error.recipients)
        return ToolOutcome.error(ToolErrorCode.RECIPIENT_REJECTED, f"The SMTP server refused: {refused}.")
    if isinstance(error, smtplib.SMTPSenderRefused | smtplib.SMTPDataError):
        return ToolOutcome.error(ToolErrorCode.UPSTREAM_INVALID_REQUEST, "The SMTP server refused the message.")
    if isinstance(error, ValueError):
        return ToolOutcome.error(ToolErrorCode.UPSTREAM_INVALID_REQUEST, "The SMTP settings are not valid.")
    return failure_outcome(error)
