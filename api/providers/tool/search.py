"""Web search tools: Tavily, Brave Search, and self-hosted SearXNG, each its own plugin (spec P3-02, item 8).

Sources (read 2026-12-09):
- Tavily: `POST https://api.tavily.com/search` with the key as a bearer token; results carry
  `title`, `url`, and `content`.
- Brave Search: `GET https://api.search.brave.com/res/v1/web/search` with the key in
  `X-Subscription-Token`; results are in `web.results` with `title`, `url`, and `description`.
- SearXNG: `GET <instance>/search?q=…&format=json`; the instance answers 403 unless JSON output is
  enabled in its `settings.yml`. Results carry `title`, `url`, and `content`.

Every request goes through the guarded client; the SearXNG URL is the admin's, so an instance on a
private network must be in the operator's allowed networks.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import BaseModel, Field

from enums.providers import FieldType
from enums.tools import ToolErrorCode
from libs.outbound_http import OutboundHttp, OutboundRefusedError
from providers.tool.base import (
    NativeToolPlugin,
    ToolArguments,
    as_check,
    failure_outcome,
    parse_arguments,
    schema_of,
    status_outcome,
)
from providers.tool.web import USER_AGENT, fixed_headers
from services.chat.contracts import ToolOutcome
from services.providers.contracts import ConnectionCheck, CredentialValues, FormField
from services.tools.contracts import ToolHints, ToolInvocation, ToolPluginManifest, ToolSpec

TAVILY_URL = "https://api.tavily.com/search"
BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
SEARCH_TIMEOUT = httpx.Timeout(20.0, connect=5.0)
DEFAULT_RESULTS = 5
MAX_RESULTS = 10
SEARXNG_JSON_HINT = "The SearXNG instance refused JSON output: enable the json format in its settings.yml."


class SearchArgs(ToolArguments):
    query: str = Field(min_length=1, max_length=400, description="What to search for.")
    max_results: int = Field(default=DEFAULT_RESULTS, ge=1, le=MAX_RESULTS, description="How many results.")


@dataclass(frozen=True, slots=True)
class SearchHit:
    title: str
    url: str
    snippet: str


class _Hit(BaseModel):
    title: str = ""
    url: str = ""
    content: str = ""
    description: str = ""


class _Hits(BaseModel):
    results: list[_Hit] = []


class _BraveWeb(BaseModel):
    web: _Hits = _Hits()


def format_hits(hits: list[SearchHit]) -> str:
    if not hits:
        return "No results."
    return "\n\n".join(f"{n}. {h.title}\n{h.url}\n{h.snippet}".rstrip() for n, h in enumerate(hits, start=1))


def _spec(name: str, label: str, engine: str) -> ToolSpec:
    return ToolSpec(
        name=name,
        label=label,
        description=f"Searches the web with {engine} and returns titles, links, and snippets.",
        model_description=f"Search the web with {engine}. Returns a numbered list of titles, URLs, and snippets. "
        "Use it for recent or public information that is not in the knowledge base; read a result with "
        "fetch_page when the snippet is not enough.",
        parameters=schema_of(SearchArgs),
        hints=ToolHints(read_only=True),
    )


_API_KEY = FormField(name="api_key", label="API key", type=FieldType.SECRET, required=True)

TAVILY = ToolPluginManifest(
    name="tavily",
    label="Tavily",
    description="Web search with Tavily. Needs a Tavily API key.",
    credential_schema=(_API_KEY,),
    tools=(_spec("tavily_search", "Tavily search", "Tavily"),),
)
BRAVE = ToolPluginManifest(
    name="brave_search",
    label="Brave Search",
    description="Web search with the Brave Search API. Needs a Brave Search API key.",
    credential_schema=(_API_KEY,),
    tools=(_spec("brave_search", "Brave search", "Brave Search"),),
)
SEARXNG = ToolPluginManifest(
    name="searxng",
    label="SearXNG",
    description="Web search with your own SearXNG instance. JSON output must be enabled on the instance.",
    credential_schema=(
        FormField(
            name="base_url",
            label="Instance URL",
            type=FieldType.TEXT,
            required=True,
            placeholder="https://search.example.com",
            is_address=True,
        ),
        FormField(
            name="auth_header",
            label="Auth header",
            type=FieldType.SECRET,
            placeholder="Authorization: Bearer …",
            help="Only for an instance behind authentication: one 'Name: value' line.",
        ),
    ),
    tools=(_spec("searxng_search", "SearXNG search", "SearXNG"),),
)

type Fetch = Callable[[httpx.Client, SearchArgs, CredentialValues], httpx.Response]
type Parse = Callable[[Any], list[SearchHit]]


@dataclass(frozen=True, slots=True)
class _Engine:
    """One search engine: how to send the query, how to read the results, and its name in messages."""

    manifest: ToolPluginManifest
    fetch: Fetch
    parse: Parse
    service: str
    forbidden_hint: str | None = None
    """What a 403 means for this engine, when it means more than refused credentials."""


class _SearchPlugin(NativeToolPlugin):
    def __init__(self, engine: _Engine, outbound: OutboundHttp) -> None:
        super().__init__(engine.manifest, {engine.manifest.tools[0].name: self._search})
        self._engine = engine
        self._outbound = outbound

    def check_connection(self, credentials: CredentialValues) -> ConnectionCheck:
        return as_check(self.search(SearchArgs(query="weather", max_results=1), credentials))

    def search(self, args: SearchArgs, credentials: CredentialValues) -> ToolOutcome:
        try:
            with self._outbound.client() as client:
                client.timeout = SEARCH_TIMEOUT
                response = self._engine.fetch(client, args, credentials)
        except (httpx.HTTPError, OutboundRefusedError) as error:
            return failure_outcome(error)
        service = self._engine.service
        if response.status_code == 403 and self._engine.forbidden_hint:
            return ToolOutcome.error(ToolErrorCode.UPSTREAM_INVALID_REQUEST, self._engine.forbidden_hint)
        if response.status_code >= 400:
            return status_outcome(response.status_code, service)
        try:
            hits = self._engine.parse(response.json())
        except ValueError:  # also a pydantic ValidationError
            return ToolOutcome.error(
                ToolErrorCode.UPSTREAM_INVALID_REQUEST, f"{service} returned an answer that is not search results."
            )
        return ToolOutcome.ok(format_hits(hits[: args.max_results]))

    def _search(self, invocation: ToolInvocation) -> ToolOutcome:
        args = parse_arguments(SearchArgs, invocation.call.arguments)
        if isinstance(args, ToolOutcome):
            return args
        return self.search(args, invocation.credentials)


def _tavily_fetch(client: httpx.Client, args: SearchArgs, credentials: CredentialValues) -> httpx.Response:
    return client.post(
        TAVILY_URL,
        json={"query": args.query, "max_results": args.max_results},
        headers={"Authorization": f"Bearer {credentials.get('api_key', '')}", "User-Agent": USER_AGENT},
    )


def _brave_fetch(client: httpx.Client, args: SearchArgs, credentials: CredentialValues) -> httpx.Response:
    return client.get(
        BRAVE_URL,
        params={"q": args.query, "count": args.max_results},
        headers={
            "X-Subscription-Token": credentials.get("api_key", ""),
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )


def _searxng_fetch(client: httpx.Client, args: SearchArgs, credentials: CredentialValues) -> httpx.Response:
    base = credentials.get("base_url", "").rstrip("/")
    headers: Mapping[str, str] = {"User-Agent": USER_AGENT, **fixed_headers(credentials.get("auth_header", ""))}
    return client.get(f"{base}/search", params={"q": args.query, "format": "json"}, headers=headers)


def _hits(results: list[_Hit]) -> list[SearchHit]:
    return [SearchHit(h.title, h.url, (h.content or h.description).strip()) for h in results if h.url]


def _parse_results(body: Any) -> list[SearchHit]:
    return _hits(_Hits.model_validate(body).results)


def _parse_brave(body: Any) -> list[SearchHit]:
    return _hits(_BraveWeb.model_validate(body).web.results)


def tavily_plugin(outbound: OutboundHttp) -> NativeToolPlugin:
    return _SearchPlugin(_Engine(TAVILY, _tavily_fetch, _parse_results, "Tavily"), outbound)


def brave_plugin(outbound: OutboundHttp) -> NativeToolPlugin:
    return _SearchPlugin(_Engine(BRAVE, _brave_fetch, _parse_brave, "Brave Search"), outbound)


def searxng_plugin(outbound: OutboundHttp) -> NativeToolPlugin:
    return _SearchPlugin(_Engine(SEARXNG, _searxng_fetch, _parse_results, "SearXNG", SEARXNG_JSON_HINT), outbound)
