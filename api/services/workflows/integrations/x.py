"""X's API v2: https://docs.x.com/x-api (spec W11-04)."""

import re
from collections.abc import Iterable, Iterator
from typing import Any
from urllib.parse import urlsplit

from services.workflows.integrations.base import Api, Call, Integration, Row, at, moment
from services.workflows.run_contracts import NodeFailedError

LEAST, MOST = 10, 100
"""Posts one search request may give."""
SITES = frozenset({"x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"})


def _path(text: str, what: str) -> list[str]:
    """The parts of a link to X. Raises for any other site."""
    parts = urlsplit(text)
    if parts.hostname not in SITES:
        raise NodeFailedError("invalid_value", f"{text[:100]} is not {what} on X.")
    return [part for part in parts.path.split("/") if part]


def _numbered(text: str, before: str, what: str) -> str:
    """An id, or the one after `before` in a link."""
    text = text.strip()
    if re.fullmatch(r"\d+", text):
        return text
    parts = _path(text, what)
    found = parts[parts.index(before) + 1 :][:1] if before in parts else []
    if not found or not re.fullmatch(r"\d+", found[0]):
        raise NodeFailedError("invalid_value", f"{text[:100]} is not {what} on X.")
    return found[0]


def _post_id(text: str) -> str:
    return _numbered(text, "status", "a post")


def _data(answer: Any) -> Any:
    """X answers 200 with `errors` when there is nothing to give."""
    if isinstance(answer, dict) and answer.get("data") is None and answer.get("errors"):
        first = answer["errors"][0]
        raise NodeFailedError("service_refused", str(first.get("detail") or first.get("title"))[:300])
    return answer.get("data") if isinstance(answer, dict) else answer


def _found_user(api: Api, text: str) -> Row:
    text = text.strip()
    if re.fullmatch(r"\d+", text):
        return _data(api.get(at("users", text)))
    name = _path(text, "a person")[0] if "/" in text else text.removeprefix("@")
    return _data(api.get(at("users", "by", "username", name)))


def _me(api: Api) -> str:
    return _data(api.get("/users/me"))["id"]


def _search(call: Call) -> Iterable[Row]:
    values, size = call.values, call.page_size or MOST
    query = {
        "query": values["query"],
        "max_results": max(LEAST, min(size, MOST)),
        "sort_order": values.get("sort"),
        "start_time": _time("after", values.get("after")),
        "end_time": _time("before", values.get("before")),
        "tweet.fields": values.get("tweet_fields"),
    }
    return call.first(_pages(call.api, query))


def _pages(api: Api, query: Row) -> Iterator[Row]:
    while True:
        found = api.get("/tweets/search/recent", query)
        yield from _data(found) or []
        following = (found.get("meta") or {}).get("next_token")
        if not following:
            return
        query = {**query, "next_token": following}


def _time(name: str, text: str | None) -> str | None:
    if not text:
        return None
    when = moment(name, text)
    return when.isoformat().replace("+00:00", "Z") if when.tzinfo else f"{when.isoformat()}Z"


def _post(call: Call) -> Iterable[Row]:
    values = call.values
    body: Row = {"text": values["text"]}
    if reply := values.get("reply_to"):
        body["reply"] = {"in_reply_to_tweet_id": _post_id(reply)}
    if quote := values.get("quote"):
        body["quote_tweet_id"] = _post_id(quote)
    if media := values.get("media_ids"):
        body["media"] = {"media_ids": [str(each) for each in media]}
    if place := values.get("place_id"):
        body["geo"] = {"place_id": place}
    return [_data(call.api.call("POST", "/tweets", body=body))]


def _delete(call: Call) -> Iterable[Row]:
    return [_data(call.api.call("DELETE", at("tweets", _post_id(call.values["post_id"]))))]


def _as_me(call: Call, what: str) -> Iterable[Row]:
    post = _post_id(call.values["post_id"])
    return [_data(call.api.call("POST", at("users", _me(call.api), what), body={"tweet_id": post}))]


def _user(call: Call) -> Iterable[Row]:
    if call.values.get("me"):
        return [_data(call.api.get("/users/me"))]
    return [_found_user(call.api, call.values["user"])]


def _list_add(call: Call) -> Iterable[Row]:
    members = at("lists", _numbered(call.values["list_id"], "lists", "a list"), "members")
    user = _found_user(call.api, call.values["user"])["id"]
    return [_data(call.api.call("POST", members, body={"user_id": user}))]


def _message(call: Call) -> Iterable[Row]:
    user = _found_user(call.api, call.values["user"])["id"]
    body: Row = {"text": call.values["text"]}
    if media := call.values.get("media_ids"):
        body["attachments"] = [{"media_id": str(media[0])}]
    return [_data(call.api.call("POST", at("dm_conversations", "with", user, "messages"), body=body))]


X = Integration(
    "https://api.x.com/2",
    {
        "search": _search,
        "post": _post,
        "delete": _delete,
        "like": lambda call: _as_me(call, "likes"),
        "repost": lambda call: _as_me(call, "retweets"),
        "user": _user,
        "list_add": _list_add,
        "message": _message,
    },
)
