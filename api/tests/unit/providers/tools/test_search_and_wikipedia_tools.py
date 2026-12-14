"""Web search plugins and Wikipedia (spec P3-02, items 8 and 9), against fake HTTP answers."""

import httpx
import pytest

from enums.providers import ProviderErrorKind
from enums.tools import ToolErrorCode
from providers.tool.search import brave_plugin, searxng_plugin, tavily_plugin
from providers.tool.wikipedia import WikipediaToolPlugin
from tests.fakes.tools import MockOutbound, invocation

KEY = {"api_key": "search-key-1234567890"}


def answer(status: int = 200, body: object | None = None) -> MockOutbound:
    return MockOutbound(lambda _: httpx.Response(status, json=body if body is not None else {}))


def test_tavily_sends_the_key_as_bearer_and_lists_results() -> None:
    outbound = answer(body={"results": [{"title": "A", "url": "https://a.example", "content": "About A"}]})

    outcome = tavily_plugin(outbound).invoke(
        invocation("tavily_search", {"query": "a", "max_results": 3}, credentials=KEY)
    )

    [sent] = outbound.requests
    assert str(sent.url) == "https://api.tavily.com/search"
    assert sent.headers["authorization"] == "Bearer search-key-1234567890"
    assert outcome.text == "1. A\nhttps://a.example\nAbout A"


def test_brave_sends_the_subscription_token_and_reads_web_results() -> None:
    body = {"web": {"results": [{"title": "B", "url": "https://b.example", "description": "About B"}]}}
    outbound = answer(body=body)

    outcome = brave_plugin(outbound).invoke(invocation("brave_search", {"query": "b"}, credentials=KEY))

    [sent] = outbound.requests
    assert sent.url.host == "api.search.brave.com"
    assert sent.headers["x-subscription-token"] == KEY["api_key"]
    assert sent.url.params["count"] == "5"
    assert outcome.text == "1. B\nhttps://b.example\nAbout B"


def test_searxng_calls_the_admin_instance_with_json_format() -> None:
    outbound = answer(body={"results": [{"title": "C", "url": "https://c.example", "content": "About C"}]})
    credentials = {"base_url": "https://search.example.com/", "auth_header": "X-Token: t1"}

    outcome = searxng_plugin(outbound).invoke(invocation("searxng_search", {"query": "c"}, credentials=credentials))

    [sent] = outbound.requests
    assert str(sent.url).startswith("https://search.example.com/search?")
    assert sent.url.params["format"] == "json"
    assert sent.headers["x-token"] == "t1"
    assert outcome.text.startswith("1. C")


def test_results_are_cut_to_max_results_and_empty_results_say_so() -> None:
    many = {"results": [{"title": str(n), "url": f"https://{n}.example"} for n in range(9)]}

    cut = tavily_plugin(answer(body=many)).invoke(
        invocation("tavily_search", {"query": "x", "max_results": 2}, credentials=KEY)
    )
    empty = tavily_plugin(answer(body={"results": []})).invoke(
        invocation("tavily_search", {"query": "x"}, credentials=KEY)
    )

    assert cut.text.count("https://") == 2
    assert empty.text == "No results."


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, ToolErrorCode.UPSTREAM_AUTHENTICATION),
        (429, ToolErrorCode.UPSTREAM_RATE_LIMITED),
        (503, ToolErrorCode.UPSTREAM_UNAVAILABLE),
        (400, ToolErrorCode.UPSTREAM_INVALID_REQUEST),
    ],
)
def test_upstream_errors_map_to_codes(status, code) -> None:
    outcome = brave_plugin(answer(status)).invoke(invocation("brave_search", {"query": "x"}, credentials=KEY))

    assert outcome.error_code == code


def test_searxng_403_explains_the_json_setting() -> None:
    outcome = searxng_plugin(answer(403)).invoke(
        invocation("searxng_search", {"query": "x"}, credentials={"base_url": "https://s.example"})
    )

    assert outcome.error_code == ToolErrorCode.UPSTREAM_INVALID_REQUEST
    assert "json" in outcome.text


def test_max_results_above_ten_is_invalid() -> None:
    outcome = tavily_plugin(answer()).invoke(
        invocation("tavily_search", {"query": "x", "max_results": 11}, credentials=KEY)
    )

    assert outcome.error_code == ToolErrorCode.INVALID_ARGUMENTS


def test_connection_check_makes_one_search() -> None:
    good = tavily_plugin(answer(body={"results": []})).check_connection(KEY)
    bad = tavily_plugin(answer(401)).check_connection(KEY)

    assert good.ok
    assert (bad.ok, bad.error_kind) == (False, ProviderErrorKind.AUTH)


def wiki(body: object) -> MockOutbound:
    return answer(body=body)


def test_wikipedia_search_uses_the_language_and_a_descriptive_user_agent() -> None:
    outbound = wiki({"query": {"search": [{"title": "Hà Nội", "snippet": 'Thủ đô <span class="m">Việt Nam</span>'}]}})

    outcome = WikipediaToolPlugin(outbound).invoke(
        invocation("wikipedia_search", {"query": "Hà Nội", "language": "vi"})
    )

    [sent] = outbound.requests
    assert sent.url.host == "vi.wikipedia.org"
    assert sent.headers["user-agent"].startswith("AgentHarness/")
    assert outcome.text == "1. Hà Nội\nThủ đô Việt Nam"


def test_wikipedia_defaults_to_the_admin_language() -> None:
    outbound = wiki({"query": {"search": []}})

    outcome = WikipediaToolPlugin(outbound).invoke(
        invocation("wikipedia_search", {"query": "x"}, settings={"language": "ja"})
    )

    assert outbound.requests[0].url.host == "ja.wikipedia.org"
    assert outcome.text == "No articles found."


def test_wikipedia_read_returns_plain_text_or_not_found() -> None:
    found = WikipediaToolPlugin(wiki({"query": {"pages": [{"title": "Tokyo", "extract": "Tokyo is..."}]}})).invoke(
        invocation("wikipedia_read", {"title": "Tokyo"})
    )
    missing = WikipediaToolPlugin(wiki({"query": {"pages": [{"title": "Nope", "missing": True}]}})).invoke(
        invocation("wikipedia_read", {"title": "Nope"})
    )

    assert found.text == "Title: Tokyo\n\nTokyo is..."
    assert missing.error_code == ToolErrorCode.NOT_FOUND


@pytest.mark.parametrize("language", ["evil.com/x", "en.attacker", "e"])
def test_wikipedia_refuses_a_language_that_could_change_the_host(language) -> None:
    outbound = wiki({})

    outcome = WikipediaToolPlugin(outbound).invoke(invocation("wikipedia_search", {"query": "x", "language": language}))

    assert outcome.error_code == ToolErrorCode.INVALID_ARGUMENTS
    assert outbound.requests == []
