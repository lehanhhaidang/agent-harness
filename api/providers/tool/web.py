"""Web tools: read a page, and call HTTP endpoints on hosts the admin allows (spec P3-02, item 7).

Every request goes through a client from the guarded `OutboundHttp`, so neither the model nor
the admin can reach internal addresses. `http_request` also checks the host of every request,
redirects included, against the admin's `allowed_hosts`; an empty list allows nothing.
"""

import json
from collections.abc import Mapping
from typing import Literal

import httpx
import trafilatura
from bs4 import BeautifulSoup
from pydantic import Field, field_validator

from enums.providers import FieldType
from enums.tools import ToolErrorCode
from libs.outbound_http import OutboundHttp, OutboundRefusedError
from providers.tool.base import (
    DEFAULT_DOWNLOAD_MAX_BYTES,
    TRUNCATED_NOTE,
    Download,
    NativeToolPlugin,
    ToolArguments,
    download,
    failure_outcome,
    parse_arguments,
    schema_of,
)
from services.chat.contracts import ToolOutcome
from services.providers.contracts import FormField
from services.tools.contracts import ToolHints, ToolInvocation, ToolPluginManifest, ToolSpec

USER_AGENT = "AgentHarness/0.1 (+https://github.com/lehanhhaidang/agent-harness)"
REQUEST_TIMEOUT = httpx.Timeout(20.0, connect=5.0)
TEXT_TYPES = frozenset({"text/plain", "text/markdown", "text/csv", "application/json", "application/xml", "text/xml"})
HTML_TYPES = frozenset({"text/html", "application/xhtml+xml"})


def _web_url(url: str) -> str:
    try:
        scheme = httpx.URL(url).scheme
    except httpx.InvalidURL as error:
        raise ValueError("must be an http or https URL") from error
    if scheme not in {"http", "https"}:
        raise ValueError("must be an http or https URL")
    return url


class FetchPageArgs(ToolArguments):
    url: str = Field(description="Full http or https URL of the page.")

    _check_url = field_validator("url")(_web_url)


class HttpRequestArgs(ToolArguments):
    method: Literal["GET", "POST"] = Field(default="GET")
    url: str = Field(description="Full http or https URL; its host must be one the admin allows.")
    query: dict[str, str] | None = Field(default=None, description="Query string parameters.")
    body: dict[str, object] | list[object] | str | None = Field(
        default=None, description="POST body: JSON (an object or a list) or plain text."
    )

    _check_url = field_validator("url")(_web_url)


MANIFEST = ToolPluginManifest(
    name="web",
    label="Web",
    description="Read web pages, and call HTTP endpoints on hosts you allow.",
    credential_schema=(),
    tools=(
        ToolSpec(
            name="fetch_page",
            label="Fetch page",
            description="Reads a web page and returns its title and main text.",
            model_description="Read a public web page and return its title and main text. Use it to read a URL the "
            "user gives or one found by a search.",
            parameters=schema_of(FetchPageArgs),
            hints=ToolHints(read_only=True),
        ),
        ToolSpec(
            name="http_request",
            label="HTTP request",
            description="Calls an HTTP endpoint (GET or POST) on a host the admin allows.",
            model_description="Send a GET or POST request to an HTTP API and return the status code and the body. "
            "Only some hosts are allowed; a refused host returns host_not_allowed.",
            parameters=schema_of(HttpRequestArgs),
            settings_schema=(
                FormField(
                    name="allowed_hosts",
                    label="Allowed hosts",
                    type=FieldType.TEXT,
                    required=True,
                    placeholder="api.example.com, *.example.org",
                    help="Hosts the tool may call, separated by commas or new lines. *.example.com allows its "
                    "subdomains. An empty list allows nothing.",
                ),
                FormField(
                    name="headers",
                    label="Fixed headers",
                    type=FieldType.SECRET,
                    placeholder="Authorization: Bearer …",
                    help="Sent with every request, one 'Name: value' per line. The model never sees them.",
                ),
            ),
            hints=ToolHints(destructive=True),
        ),
    ),
)


class HostNotAllowedError(Exception):
    """Raised by the request hook when a request (or a redirect) leaves the admin's allowed hosts."""


class WebToolPlugin(NativeToolPlugin):
    def __init__(self, outbound: OutboundHttp, max_bytes: int = DEFAULT_DOWNLOAD_MAX_BYTES) -> None:
        super().__init__(MANIFEST, {"fetch_page": self._fetch_page, "http_request": self._http_request})
        self._outbound = outbound
        self._max_bytes = max_bytes

    def _fetch_page(self, invocation: ToolInvocation) -> ToolOutcome:
        args = parse_arguments(FetchPageArgs, invocation.call.arguments)
        if isinstance(args, ToolOutcome):
            return args
        try:
            with self._outbound.client() as client:
                request = client.build_request("GET", args.url, headers={"User-Agent": USER_AGENT})
                client.timeout = REQUEST_TIMEOUT
                client.follow_redirects = True
                page = download(client, request, self._max_bytes)
        except (httpx.HTTPError, OutboundRefusedError, ValueError) as error:
            return _request_failure(error)
        if page.response.status_code >= 400:
            return ToolOutcome.error(
                ToolErrorCode.UPSTREAM_INVALID_REQUEST, f"The page answered with status {page.response.status_code}."
            )
        return _page_text(page)

    def _http_request(self, invocation: ToolInvocation) -> ToolOutcome:
        args = parse_arguments(HttpRequestArgs, invocation.call.arguments)
        if isinstance(args, ToolOutcome):
            return args
        allowed = allowed_hosts(invocation.settings.get("allowed_hosts", ""))
        headers = {"User-Agent": USER_AGENT, **fixed_headers(invocation.settings.get("headers", ""))}
        try:
            with self._outbound.client() as client:
                client.timeout = REQUEST_TIMEOUT
                client.follow_redirects = True
                client.event_hooks = {"request": [_host_check(allowed)]}
                request = _build(client, args, headers)
                reply = download(client, request, self._max_bytes)
        except HostNotAllowedError as error:
            return ToolOutcome.error(ToolErrorCode.HOST_NOT_ALLOWED, str(error))
        except (httpx.HTTPError, OutboundRefusedError, ValueError) as error:
            return _request_failure(error)
        note = TRUNCATED_NOTE if reply.truncated else ""
        return ToolOutcome.ok(f"Status: {reply.response.status_code}\n\n{reply.text()}{note}")


def allowed_hosts(text: str) -> tuple[str, ...]:
    """The admin's host list: commas or new lines between entries, compared without case."""
    return tuple(h.strip().lower().rstrip(".") for h in text.replace("\n", ",").split(",") if h.strip())


def host_allowed(host: str, allowed: tuple[str, ...]) -> bool:
    """Exact hosts match themselves; `*.example.com` matches its subdomains but not example.com."""
    name = host.lower().rstrip(".")
    for entry in allowed:
        if entry.startswith("*."):
            if name.endswith(entry[1:]) and name != entry[2:]:
                return True
        elif name == entry:
            return True
    return False


def fixed_headers(text: str) -> dict[str, str]:
    """'Name: value' per line; lines without a colon are ignored."""
    headers: dict[str, str] = {}
    for line in text.splitlines():
        name, sep, value = line.partition(":")
        if sep and name.strip():
            headers[name.strip()] = value.strip()
    return headers


def _host_check(allowed: tuple[str, ...]):
    def check(request: httpx.Request) -> None:
        if not host_allowed(request.url.host, allowed):
            raise HostNotAllowedError(f"The host {request.url.host} is not in the allowed hosts for this tool.")

    return check


def _build(client: httpx.Client, args: HttpRequestArgs, headers: Mapping[str, str]) -> httpx.Request:
    params = dict(args.query or {})
    if args.method == "GET" or args.body is None:
        return client.build_request(args.method, args.url, params=params, headers=headers)
    if isinstance(args.body, str):
        return client.build_request(args.method, args.url, params=params, headers=headers, content=args.body)
    return client.build_request(
        args.method,
        args.url,
        params=params,
        headers={**headers, "Content-Type": "application/json"},
        content=json.dumps(args.body),
    )


def _request_failure(error: Exception) -> ToolOutcome:
    if isinstance(error, httpx.InvalidURL | httpx.UnsupportedProtocol | ValueError) and not isinstance(
        error, OutboundRefusedError
    ):
        return ToolOutcome.error(ToolErrorCode.INVALID_ARGUMENTS, "The URL is not a valid http or https URL.")
    return failure_outcome(error)


def _page_text(page: Download) -> ToolOutcome:
    note = TRUNCATED_NOTE if page.truncated else ""
    if page.content_type in HTML_TYPES:
        html = page.text()
        title, text = _main_text(html)
        heading = f"Title: {title}\n\n" if title else ""
        return ToolOutcome.ok(f"{heading}{text}{note}")
    if page.content_type in TEXT_TYPES or page.content_type.startswith("text/"):
        return ToolOutcome.ok(f"{page.text()}{note}")
    return ToolOutcome.error(
        ToolErrorCode.UNSUPPORTED_CONTENT, f"This page is {page.content_type or 'of an unknown type'}, not a web page."
    )


def _main_text(html: str) -> tuple[str, str]:
    """The page title and its main text; the whole page's text when no main content is found."""
    metadata = trafilatura.extract_metadata(html)
    title = (metadata.title if metadata else None) or ""
    text = trafilatura.extract(html, include_comments=False, include_tables=True)
    if not text:
        text = BeautifulSoup(html, "html.parser").get_text("\n", strip=True)
    return title, text
