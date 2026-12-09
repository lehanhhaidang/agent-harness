"""Wikipedia tools: search, and read an article as plain text (spec P3-02, item 9).

Sources: the MediaWiki Action API (`list=search`, and `prop=extracts` with `explaintext`), and
Wikimedia's access policy, which requires a descriptive `User-Agent` and may block generic ones.
The language is a Wikipedia subdomain, checked against a pattern so it cannot change the host.
"""

import re

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from enums.providers import FieldType
from enums.tools import ToolErrorCode
from libs.outbound_http import OutboundHttp, OutboundRefusedError
from providers.tool.base import (
    NativeToolPlugin,
    ToolArguments,
    failure_outcome,
    parse_arguments,
    schema_of,
    status_outcome,
)
from providers.tool.web import USER_AGENT
from services.chat.contracts import ToolOutcome
from services.providers.contracts import FormField
from services.tools.contracts import ToolHints, ToolInvocation, ToolPluginManifest, ToolSpec

DEFAULT_LANGUAGE = "en"
SEARCH_LIMIT = 5
LANGUAGE = re.compile(r"^[a-z]{2,3}(-[a-z0-9]+)*$")
TIMEOUT = httpx.Timeout(20.0, connect=5.0)


class WikipediaSearchArgs(ToolArguments):
    query: str = Field(min_length=1, max_length=300)
    language: str | None = Field(default=None, description="Wikipedia language code, such as en, vi, zh, or ja.")


class WikipediaReadArgs(ToolArguments):
    title: str = Field(min_length=1, max_length=300, description="The article title, as found by wikipedia_search.")
    language: str | None = Field(default=None, description="Wikipedia language code, such as en, vi, zh, or ja.")


class _Found(BaseModel):
    title: str
    snippet: str = ""


class _Page(BaseModel):
    title: str = ""
    extract: str = ""
    missing: bool = False


class _Query(BaseModel):
    search: list[_Found] = []
    pages: list[_Page] = []


class _Answer(BaseModel):
    query: _Query = _Query()


_LANGUAGE_SETTING = FormField(
    name="language",
    label="Default language",
    type=FieldType.TEXT,
    default=DEFAULT_LANGUAGE,
    placeholder="vi",
    help="Wikipedia language code used when the model does not name one.",
)

MANIFEST = ToolPluginManifest(
    name="wikipedia",
    label="Wikipedia",
    description="Search Wikipedia and read articles, in any language Wikipedia serves. No key needed.",
    credential_schema=(),
    tools=(
        ToolSpec(
            name="wikipedia_search",
            label="Search Wikipedia",
            description="Finds Wikipedia articles and returns their titles with snippets.",
            model_description="Search Wikipedia. Returns up to 5 article titles with snippets; read one with "
            "wikipedia_read.",
            parameters=schema_of(WikipediaSearchArgs),
            settings_schema=(_LANGUAGE_SETTING,),
            hints=ToolHints(read_only=True),
        ),
        ToolSpec(
            name="wikipedia_read",
            label="Read Wikipedia article",
            description="Returns a Wikipedia article as plain text.",
            model_description="Read a Wikipedia article as plain text, by its exact title.",
            parameters=schema_of(WikipediaReadArgs),
            settings_schema=(_LANGUAGE_SETTING,),
            hints=ToolHints(read_only=True),
        ),
    ),
)


class WikipediaToolPlugin(NativeToolPlugin):
    def __init__(self, outbound: OutboundHttp) -> None:
        super().__init__(MANIFEST, {"wikipedia_search": self._search, "wikipedia_read": self._read})
        self._outbound = outbound

    def _search(self, invocation: ToolInvocation) -> ToolOutcome:
        args = parse_arguments(WikipediaSearchArgs, invocation.call.arguments)
        if isinstance(args, ToolOutcome):
            return args
        params = {"list": "search", "srsearch": args.query, "srlimit": str(SEARCH_LIMIT)}
        answer = self._query(_language(args.language, invocation), params)
        if isinstance(answer, ToolOutcome):
            return answer
        found = answer.query.search
        if not found:
            return ToolOutcome.ok("No articles found.")
        return ToolOutcome.ok("\n\n".join(f"{n}. {f.title}\n{_plain(f.snippet)}" for n, f in enumerate(found, 1)))

    def _read(self, invocation: ToolInvocation) -> ToolOutcome:
        args = parse_arguments(WikipediaReadArgs, invocation.call.arguments)
        if isinstance(args, ToolOutcome):
            return args
        params = {"prop": "extracts", "explaintext": "1", "redirects": "1", "titles": args.title}
        answer = self._query(_language(args.language, invocation), params)
        if isinstance(answer, ToolOutcome):
            return answer
        page = next((p for p in answer.query.pages if not p.missing and p.extract), None)
        if page is None:
            return ToolOutcome.error(ToolErrorCode.NOT_FOUND, f"No Wikipedia article is titled {args.title}.")
        return ToolOutcome.ok(f"Title: {page.title}\n\n{page.extract}")

    def _query(self, language: str | ToolOutcome, params: dict[str, str]) -> _Answer | ToolOutcome:
        if isinstance(language, ToolOutcome):
            return language
        url = f"https://{language}.wikipedia.org/w/api.php"
        query = {"action": "query", "format": "json", "formatversion": "2", **params}
        try:
            with self._outbound.client() as client:
                client.timeout = TIMEOUT
                response = client.get(url, params=query, headers={"User-Agent": USER_AGENT})
        except (httpx.HTTPError, OutboundRefusedError) as error:
            return failure_outcome(error)
        if response.status_code >= 400:
            return status_outcome(response.status_code, "Wikipedia")
        try:
            return _Answer.model_validate(response.json())
        except ValueError:
            return ToolOutcome.error(ToolErrorCode.UPSTREAM_INVALID_REQUEST, "Wikipedia returned an unexpected answer.")


def _language(requested: str | None, invocation: ToolInvocation) -> str | ToolOutcome:
    language = (requested or invocation.settings.get("language") or DEFAULT_LANGUAGE).strip().lower()
    if not LANGUAGE.match(language):
        return ToolOutcome.error(ToolErrorCode.INVALID_ARGUMENTS, f"{language} is not a Wikipedia language code.")
    return language


def _plain(snippet: str) -> str:
    """Search snippets mark matches with HTML; the model gets the text."""
    return BeautifulSoup(snippet, "html.parser").get_text()
