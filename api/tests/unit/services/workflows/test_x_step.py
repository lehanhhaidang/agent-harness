"""X's operations (spec W11-04)."""

from typing import Any

import pytest

from enums.workflows import NodeType
from services.workflows.run_contracts import NodeFailedError
from tests.unit.services.workflows.test_service_steps import Page, Web, run

ME = {"/users/me": {"data": {"id": "7"}}}


def x(answers: dict[str, Any], **settings: Any) -> tuple[Web, list[dict[str, Any]]]:
    web = Web(answers)
    return web, run(NodeType.X, web, **settings)


def test_search_asks_for_at_least_ten_and_pages() -> None:
    answers = [
        Page({"data": [{"id": str(n)} for n in range(10)], "meta": {"next_token": "t2"}}),
        Page({"data": [{"id": "10"}, {"id": "11"}, {"id": "12"}], "meta": {}}),
    ]
    settings = {"query": "from:nasa", "sort": "recency", "after": "2026-12-20", "tweet_fields": "created_at, lang"}
    web, rows = x({"/tweets/search/recent": answers}, operation="search", limit=12, **settings)
    first = {"query": "from:nasa", "max_results": "12", "sort_order": "recency", "tweet.fields": "created_at,lang"}
    assert web.sent[0][2] == {**first, "start_time": "2026-12-20T00:00:00Z"}
    assert (web.sent[1][2]["next_token"], len(rows)) == ("t2", 12)

    web, rows = x({"/tweets/search/recent": {"meta": {"result_count": 0}}}, operation="search", query="q", limit=3)
    assert (web.sent[0][2]["max_results"], rows) == ("10", [])


def test_a_post_with_what_it_answers() -> None:
    link = "https://x.com/nasa/status/1187836157394112513?s=20"
    web, rows = x(
        {"/tweets": {"data": {"id": "1", "text": "Hi"}}}, operation="post", text="Hi", reply_to=link, quote="5"
    )
    body = {"text": "Hi", "reply": {"in_reply_to_tweet_id": "1187836157394112513"}, "quote_tweet_id": "5"}
    assert (web.sent, rows) == ([("POST", "/2/tweets", {}, body)], [{"id": "1", "text": "Hi"}])


def test_likes_and_reposts_are_made_by_the_signed_in_account() -> None:
    web, _ = x({**ME, "/likes": {"data": {"liked": True}}}, operation="like", post_id="5")
    assert web.sent[1][:2] == ("POST", "/2/users/7/likes")
    assert web.sent[1][3] == {"tweet_id": "5"}
    web, _ = x({**ME, "/retweets": {"data": {"retweeted": True}}}, operation="repost", post_id="5")
    assert web.sent[1][1] == "/2/users/7/retweets"


def test_people_by_name_id_or_link() -> None:
    found = {"/users/by/username/nasa": {"data": {"id": "9"}}, "/users/12": {"data": {"id": "12"}}, **ME}
    for user, path in (("@nasa", "by/username/nasa"), ("https://x.com/nasa", "by/username/nasa"), ("12", "12")):
        web, _ = x(found, operation="user", user=user)
        assert web.sent[0][1] == f"/2/users/{path}"
    web, rows = x(found, operation="user", me=True)
    assert (web.sent[0][1], rows) == ("/2/users/me", [{"id": "7"}])


def test_lists_messages_and_deleting() -> None:
    nasa = {"/users/by/username/nasa": {"data": {"id": "9"}}}
    web, _ = x(
        {**nasa, "/members": {"data": {}}}, operation="list_add", list_id="https://x.com/i/lists/44", user="nasa"
    )
    assert (web.sent[1][1], web.sent[1][3]) == ("/2/lists/44/members", {"user_id": "9"})
    web, _ = x({**nasa, "/messages": {"data": {}}}, operation="message", user="@nasa", text="Hi")
    assert (web.sent[1][1], web.sent[1][3]) == ("/2/dm_conversations/with/9/messages", {"text": "Hi"})
    web, _ = x({"/tweets/5": {"data": {"deleted": True}}}, operation="delete", post_id="5")
    assert web.sent[0][0] == "DELETE"


def test_wrong_links_and_refusals_inside_an_answer() -> None:
    with pytest.raises(NodeFailedError, match="invalid_value"):
        x({}, operation="delete", post_id="https://evil.test/a/status/5")
    refused = {"errors": [{"title": "Not Found Error", "detail": "Could not find user."}]}
    with pytest.raises(NodeFailedError) as failed:
        x({"/users/12": refused}, operation="user", user="12")
    assert (failed.value.code, failed.value.message) == ("service_refused", "Could not find user.")
