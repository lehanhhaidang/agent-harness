"""Shared behavior of native tool plugins (spec P3-02).

A plugin declares its manifest and one handler per tool. The base class dispatches a call to
its handler, validates the model's arguments against the tool's Pydantic model, and maps
outbound failures to `ToolErrorCode`s, so a tool never raises for an expected failure.

Outbound HTTP goes through a client from the guarded `OutboundHttp`, so a URL chosen by the
model or the admin cannot reach internal addresses. Downloads are read up to a byte cap before
anything converts them to text.
"""

from collections.abc import Callable, Mapping
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from enums.providers import ProviderErrorKind
from enums.tools import ToolErrorCode
from libs.outbound_http import OutboundRefusedError, blocked_by_policy
from services.chat.contracts import InputAsk, ToolOutcome
from services.providers.contracts import ConnectionCheck, CredentialValues
from services.tools.contracts import ToolContext, ToolInvocation, ToolPluginManifest

type Handler = Callable[[ToolInvocation], ToolOutcome]
type Asker = Callable[[ToolInvocation], InputAsk | ToolOutcome | None]

DEFAULT_DOWNLOAD_MAX_BYTES = 2 * 1024 * 1024
TRUNCATED_NOTE = "\n[The response was longer than the download limit and was cut here.]"


class ToolArguments(BaseModel):
    """Base of every tool's argument model: unknown arguments are refused, not ignored."""

    model_config = ConfigDict(extra="forbid", frozen=True)


def schema_of(model: type[BaseModel]) -> dict[str, Any]:
    """The JSON schema the model sees for a tool's arguments."""
    return model.model_json_schema()


def parse_arguments[T: BaseModel](model: type[T], arguments: Mapping[str, Any]) -> T | ToolOutcome:
    """The validated arguments, or an `invalid_arguments` outcome naming what is wrong."""
    try:
        return model.model_validate(dict(arguments))
    except ValidationError as error:
        problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'arguments'}: {e['msg']}" for e in error.errors())
        return ToolOutcome.error(ToolErrorCode.INVALID_ARGUMENTS, f"Invalid arguments: {problems}")


class NativeToolPlugin:
    """A plugin whose tools are Python handlers. Subclasses set `manifest` and `handlers`."""

    def __init__(
        self, manifest: ToolPluginManifest, handlers: Mapping[str, Handler], askers: Mapping[str, Asker] | None = None
    ) -> None:
        declared = {spec.name for spec in manifest.tools}
        if declared != set(handlers) or not set(askers or {}) <= declared:
            raise ValueError(f"plugin {manifest.name}: handlers do not match the declared tools")
        self._manifest = manifest
        self._handlers = dict(handlers)
        self._askers = dict(askers or {})

    @property
    def manifest(self) -> ToolPluginManifest:
        return self._manifest

    def invoke(self, invocation: ToolInvocation) -> ToolOutcome:
        handler = self._handlers.get(invocation.tool)
        if handler is None:
            return ToolOutcome.error(ToolErrorCode.INVALID_ARGUMENTS, f"Unknown tool {invocation.tool}.")
        return handler(invocation)

    def asks(self, invocation: ToolInvocation) -> InputAsk | ToolOutcome | None:
        """What the call must ask before it runs (spec P4-01); None for a tool that asks nothing."""
        asker = self._askers.get(invocation.tool)
        return None if asker is None else asker(invocation)

    def check_connection(self, credentials: CredentialValues) -> ConnectionCheck:  # noqa: ARG002 - no credentials to check
        return ConnectionCheck(ok=True)

    def model_description(self, tool: str, context: ToolContext) -> str:  # noqa: ARG002 - the manifest's text fits every run
        """The manifest's text; a plugin whose description depends on the run overrides this."""
        return next(spec.model_description for spec in self._manifest.tools if spec.name == tool)

    def model_parameters(self, tool: str, context: ToolContext) -> Mapping[str, Any]:  # noqa: ARG002 - as above
        """The manifest's schema; a plugin whose arguments depend on the run overrides this."""
        return next(spec.parameters for spec in self._manifest.tools if spec.name == tool)


# ---------- outbound HTTP ----------


class Download:
    """A response body read up to a byte cap."""

    def __init__(self, response: httpx.Response, body: bytes, truncated: bool) -> None:
        self.response = response
        self.body = body
        self.truncated = truncated

    @property
    def content_type(self) -> str:
        return self.response.headers.get("content-type", "").split(";")[0].strip().lower()

    def text(self) -> str:
        encoding = self.response.encoding or "utf-8"
        return self.body.decode(encoding, errors="replace")


def download(client: httpx.Client, request: httpx.Request, max_bytes: int) -> Download:
    """Send `request` and read at most `max_bytes` of the body. Raises httpx and outbound errors."""
    response = client.send(request, stream=True)
    try:
        chunks: list[bytes] = []
        size = 0
        truncated = False
        for chunk in response.iter_bytes():
            room = max_bytes - size
            if len(chunk) > room:
                chunks.append(chunk[:room])
                truncated = True
                break
            chunks.append(chunk)
            size += len(chunk)
        return Download(response, b"".join(chunks), truncated)
    finally:
        response.close()


def failure_outcome(error: Exception) -> ToolOutcome:
    """An outbound failure as a tool outcome: a refused address, or an unreachable upstream."""
    if isinstance(error, OutboundRefusedError) or blocked_by_policy(error):
        return ToolOutcome.error(
            ToolErrorCode.BLOCKED_ADDRESS, "This address is not allowed: it points to a private or internal network."
        )
    return ToolOutcome.error(ToolErrorCode.UPSTREAM_UNAVAILABLE, "The service could not be reached.")


def status_outcome(status: int, service: str) -> ToolOutcome:
    """An error status from a fixed upstream API (a search engine) as a tool outcome."""
    if status in (401, 403):
        return ToolOutcome.error(ToolErrorCode.UPSTREAM_AUTHENTICATION, f"{service} rejected the credentials.")
    if status == 429:
        return ToolOutcome.error(ToolErrorCode.UPSTREAM_RATE_LIMITED, f"{service} is rate limiting requests.")
    if status >= 500:
        return ToolOutcome.error(ToolErrorCode.UPSTREAM_UNAVAILABLE, f"{service} is unavailable.")
    return ToolOutcome.error(ToolErrorCode.UPSTREAM_INVALID_REQUEST, f"{service} rejected the request ({status}).")


_CHECK_KINDS: dict[ToolErrorCode, ProviderErrorKind] = {
    ToolErrorCode.UPSTREAM_AUTHENTICATION: ProviderErrorKind.AUTH,
    ToolErrorCode.UPSTREAM_RATE_LIMITED: ProviderErrorKind.RATE_LIMIT,
    ToolErrorCode.UPSTREAM_INVALID_REQUEST: ProviderErrorKind.INVALID_REQUEST,
    ToolErrorCode.BLOCKED_ADDRESS: ProviderErrorKind.BLOCKED_ADDRESS,
}


def as_check(outcome: ToolOutcome) -> ConnectionCheck:
    """A tool outcome from a test call as a connection check result."""
    if outcome.error_code is None:
        return ConnectionCheck(ok=True)
    kind = _CHECK_KINDS.get(ToolErrorCode(outcome.error_code), ProviderErrorKind.UNAVAILABLE)
    return ConnectionCheck(ok=False, error_kind=kind, message=outcome.text or None)
