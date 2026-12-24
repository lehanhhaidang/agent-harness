"""Gmail: https://developers.google.com/workspace/gmail/api/reference/rest (spec W11-06)."""

import mimetypes
import re
from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from email import message_from_bytes, policy
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import getaddresses, parsedate_to_datetime
from html import escape, unescape
from itertools import starmap
from typing import Any

from services.workflows.integrations.base import Api, Call, Choice, Integration, Row, Run, at, iso, moment
from services.workflows.run_contracts import NodeFailedError

PAGE_SIZE = 500
MAX_FILES_BYTES = 25 * 1024 * 1024
"""Gmail refuses larger mails."""
SHOWN_HEADERS = ("From", "To", "Cc", "Bcc", "Subject")
_NOT_IN_NAMES = re.compile(r"[/\\:\0\r\n]")


def _one_line(text: str) -> str:
    """A header value cannot start another header."""
    return " ".join(text.split())


# ---------- writing ----------


def _addresses(text: str, name: str) -> str:
    """`a@x.com, Name <b@x.com>`, checked."""
    found = getaddresses([_one_line(text)])
    for _, address in found:
        try:
            whole = bool(Address(addr_spec=address).domain) and " " not in address
        except (ValueError, IndexError):
            whole = False
        if not whole:
            raise NodeFailedError("invalid_value", f"{name} holds something that is not an email address.")
    return ", ".join(starmap(_address, found))


def _address(shown: str, address: str) -> str:
    """`email.utils.formataddr` without encoding the name, which the mail does by itself."""
    if not shown:
        return address
    quoted = re.sub(r'(["\\])', r"\\\1", shown)
    return f'"{quoted}" <{address}>' if re.search(r'[][\\()<>@,:;".]', shown) else f"{shown} <{address}>"


def _mail(call: Call, headers: Mapping[str, str]) -> EmailMessage:
    values = call.values
    mail = EmailMessage(policy=policy.SMTP)
    for name, field in (("To", "to"), ("Cc", "cc"), ("Bcc", "bcc"), ("Reply-To", "replies_to")):
        if text := values.get(field):
            mail[name] = _addresses(text, name)
    for name, text in headers.items():
        if text:
            mail[name] = _one_line(text)
    mail.set_content(values["body"], subtype="html" if values["body_type"] == "html" else "plain")
    _attach(mail, call)
    return mail


def _attach(mail: EmailMessage, call: Call) -> None:
    total = 0
    for given in call.values.get("files") or []:
        name, data = call.open(given)
        total += len(data)
        if total > MAX_FILES_BYTES:
            raise NodeFailedError("file_too_large", "Gmail takes at most 25 MB of files in one mail.")
        main, _, sub = (mimetypes.guess_type(name)[0] or "application/octet-stream").partition("/")
        mail.add_attachment(data, maintype=main, subtype=sub, filename=name)


def _encoded(mail: EmailMessage, answers: Row | None = None) -> str:
    """`answers` is the message this one replies to."""
    data = mail.as_bytes()
    if answers is not None and (message_id := _ascii(_headers(answers).get("message-id", ""))):
        earlier = _ascii(_headers(answers).get("references", ""))
        # Written here as the mail library breaks ids that are longer than a line.
        lines = f"In-Reply-To: {message_id}\r\nReferences: {f'{earlier} {message_id}'.strip()}\r\n"
        data = lines.replace(" <", "\r\n <").encode() + data
    return urlsafe_b64encode(data).decode().rstrip("=")


def _ascii(text: str) -> str:
    return _one_line(text).encode("ascii", "ignore").decode()


def _own_address(api: Api) -> str:
    return api.get("/profile")["emailAddress"]


def _from(call: Call, address: str = "") -> str:
    name = call.values.get("sender_name")
    return _address(_one_line(name), address or _own_address(call.api)) if name else ""


def _send(call: Call) -> Iterable[Row]:
    mail = _mail(call, {"From": _from(call), "Subject": call.values["subject"]})
    return [call.api.call("POST", "/messages/send", body={"raw": _encoded(mail)})]


_BUTTON = (
    "display:inline-block;text-decoration:none;padding:12px 24px;margin:12px 4px 0;min-width:120px;"
    "font:600 14px Arial,sans-serif;border-radius:6px;"
)
BUTTONS: Mapping[str, str] = {
    "primary": f"{_BUTTON}background:#2f6fde;color:#fff;border:1px solid #2f6fde;",
    "secondary": f"{_BUTTON}background:#fff;color:#4a4a4a;border:1px solid #d1d1d1;",
}


def _message_ask(call: Call, link: str) -> Row:
    """A mail with the text and a button for each way to answer."""
    values = call.values
    if "," in _addresses(values["to"], "To"):
        raise NodeFailedError("invalid_value", "Ask one person: To takes a single address.")
    buttons = [(values["button_label"], link, "primary")] if values["answer_type"] != "approval" else []
    if values["answer_type"] == "approval":
        if values["approval"] == "double":
            buttons.append((values["decline_label"], f"{link}?approved=false", values["decline_style"]))
        buttons.append((values["approve_label"], f"{link}?approved=true", values["approve_style"]))
    shown = "\n".join(
        f'<a href="{escape(url)}" target="_blank" style="{BUTTONS[style]}">{escape(label)}</a>'
        for label, url, style in buttons
    )
    text = "<br>".join(escape(values["body"].strip()).splitlines())
    body = (
        '<div style="max-width:448px;margin:24px auto;padding:24px;border:1px solid #dbdfe7;border-radius:8px;'
        f'text-align:center;font:14px Arial,sans-serif;color:#4a4a4a"><p>{text}</p>{shown}</div>'
    )
    mail = replace(call, values={**values, "body": body, "body_type": "html"})
    headers = {"From": _from(call), "Subject": values["subject"]}
    return call.api.call("POST", "/messages/send", body={"raw": _encoded(_mail(mail, headers))})


def _reply(call: Call) -> Iterable[Row]:
    query = {"format": "metadata"}
    found = call.api.get(at("messages", call.values["message_id"]), query)
    headers, own = _headers(found), _own_address(call.api)
    to = _answered(headers, own, call.values["answer_to"])
    if not to:
        raise NodeFailedError("invalid_value", "The message has nobody to answer.")
    mail = _mail(call, {"From": _from(call, own), "Subject": headers.get("subject", ""), "To": ", ".join(to)})
    body = {"raw": _encoded(mail, found), "threadId": found["threadId"]}
    return [call.api.call("POST", "/messages/send", body=body)]


def _answered(headers: Mapping[str, str], own: str, who: str) -> list[str]:
    to: dict[str, None] = {}
    if who != "recipients":
        to |= dict.fromkeys(_people(headers.get("reply-to") or headers.get("from", "")))
    if who != "sender":
        to |= dict.fromkeys(_people(headers.get("to", ""), but=own.lower()))
    return list(to)


def _people(text: str, but: str = "") -> Iterator[str]:
    for shown, address in getaddresses([text]):
        if address and address.lower() != but:
            yield _address(shown, address)


def _draft_create(call: Call) -> Iterable[Row]:
    values, message, answers = call.values, {}, None
    if thread := values.get("thread_id"):
        found = call.api.get(at("threads", thread), {"format": "metadata"})
        message["threadId"], answers = thread, found["messages"][-1]
    sender = _addresses(values.get("from_alias", ""), "From") if values.get("from_alias") else ""
    mail = _mail(call, {"From": sender, "Subject": values["subject"]})
    message["raw"] = _encoded(mail, answers)
    return [call.api.call("POST", "/drafts", body={"message": message})]


# ---------- reading ----------


def _headers(found: Row) -> dict[str, str]:
    return {header["name"].lower(): header["value"] for header in (found.get("payload") or {}).get("headers") or []}


class _Reader:
    """Messages with the names of their labels, asked for once."""

    def __init__(self, call: Call) -> None:
        self.call = call
        self._labels: dict[str, str] | None = None

    def _labels_of(self, found: Row) -> list[Row]:
        if self._labels is None:
            self._labels = {label["id"]: label["name"] for label in _label_list(self.call.api)}
        ids = found.get("labelIds") or []
        return [{"id": label, "name": self._labels.get(label, label)} for label in ids]

    def message(self, message_id: str) -> Row:
        path = at("messages", message_id)
        if self.call.values.get("simple", False):
            return self.short(self.call.api.get(path, {"format": "metadata", "metadataHeaders": SHOWN_HEADERS}))
        return self.whole(self.call.api.get(path, {"format": "raw"}))

    def _known(self, found: Row) -> Row:
        date = found.get("internalDate")
        return {
            "id": found["id"],
            "thread_id": found.get("threadId"),
            "labels": self._labels_of(found),
            "snippet": unescape(found.get("snippet", "")),
            "size": found.get("sizeEstimate"),
            "date": iso(int(date)) if date else None,
        }

    def short(self, found: Row) -> Row:
        headers = _headers(found)
        return self._known(found) | {name: headers.get(name, "") for name in ("subject", "from", "to", "cc", "bcc")}

    def whole(self, found: Row) -> Row:
        raw = found["raw"]
        parsed = message_from_bytes(urlsafe_b64decode(raw + "=" * (-len(raw) % 4)), policy=policy.default)
        headers = {name.lower(): str(value) for name, value in parsed.items()}
        row = self._known(found)
        row |= {name: headers.get(name, "") for name in ("subject", "from", "to", "cc", "bcc", "reply-to")}
        row["reply_to"] = row.pop("reply-to")
        row |= {"sent_at": _date(headers.get("date", "")), "headers": headers}
        attached = list(parsed.iter_attachments()) if isinstance(parsed, EmailMessage) else []
        row |= {"text": _text(parsed, "plain"), "html": _text(parsed, "html")}
        files = [(part.get_filename() or "file", part.get_content_type(), _bytes(part)) for part in attached]
        row["attachments"] = [{"name": name, "mime": mime, "size": len(data)} for name, mime, data in files]
        if self.call.values.get("download_files"):
            row["files"] = [self.call.save(_NOT_IN_NAMES.sub("_", name)[-200:], data) for name, _, data in files]
        return row


def _date(text: str) -> str | None:
    try:
        return parsedate_to_datetime(text).isoformat()
    except (ValueError, TypeError):
        return None


def _bytes(part: Any) -> bytes:
    if part.get_content_type() == "message/rfc822":
        return part.get_payload(0).as_bytes()
    return part.get_payload(decode=True) or b""


def _text(mail: Any, kind: str) -> str:
    part = mail.get_body(preferencelist=(kind,))
    if part is None:
        return ""
    data = part.get_payload(decode=True) or b""
    try:
        return data.decode(part.get_content_charset("utf-8"), "replace")
    except LookupError:
        return data.decode("utf-8", "replace")


def _message_get(call: Call) -> Iterable[Row]:
    return [_Reader(call).message(call.values["message_id"])]


def _found(call: Call, what: str) -> Iterator[Row]:
    """The ids of messages, threads or drafts that match, page by page."""
    query: Row = {"q": _search(call.values) or None, "labelIds": tuple(call.values.get("label_ids") or ())}
    if call.values.get("spam_and_trash"):
        query["includeSpamTrash"] = True
    query["maxResults"] = min(call.page_size or PAGE_SIZE, PAGE_SIZE)
    while True:
        found = call.api.get(f"/{what}", query) or {}
        yield from found.get(what) or []
        if not found.get("nextPageToken"):
            return
        query = {**query, "pageToken": found["nextPageToken"]}


def _search(values: Mapping[str, Any]) -> str:
    words = [values.get("query", "")]
    if sender := values.get("sender"):
        words.append(f"from:{sender}")
    if (status := values.get("read_status", "both")) != "both":
        words.append(f"is:{status}")
    for name in ("after", "before"):
        if text := values.get(name):
            words.append(f"{name}:{_seconds(moment(name, text))}")
    return " ".join(word for word in words if word)


def _seconds(when: datetime) -> int:
    return int((when if when.tzinfo else when.replace(tzinfo=UTC)).timestamp())


def _messages(call: Call) -> Iterable[Row]:
    reader = _Reader(call)
    return (reader.message(found["id"]) for found in call.first(_found(call, "messages")))


def _threads(call: Call) -> Iterable[Row]:
    return ({**found, "snippet": unescape(found.get("snippet", ""))} for found in call.first(_found(call, "threads")))


def _thread_get(call: Call) -> Iterable[Row]:
    values, reader = call.values, _Reader(call)
    query = {"format": "metadata", "metadataHeaders": SHOWN_HEADERS} if values["simple"] else {"format": "minimal"}
    thread = call.api.get(at("threads", values["thread_id"]), query)
    found = thread.get("messages") or []
    messages = [reader.short(each) if values["simple"] else reader.message(each["id"]) for each in found]
    if values.get("only_messages"):
        return messages
    return [{"id": thread["id"], "history_id": thread.get("historyId"), "messages": messages}]


def _draft(reader: _Reader, draft_id: str) -> Row:
    found = reader.call.api.get(at("drafts", draft_id), {"format": "raw"})
    row = reader.whole(found["message"])
    return {**row, "id": found["id"], "message_id": row["id"]}


def _draft_get(call: Call) -> Iterable[Row]:
    return [_draft(_Reader(call), call.values["draft_id"])]


def _drafts(call: Call) -> Iterable[Row]:
    reader = _Reader(call)
    return (_draft(reader, found["id"]) for found in call.first(_found(call, "drafts")))


# ---------- changes ----------


def _delete(what: str, name: str) -> Run:
    def run(call: Call) -> Iterable[Row]:
        call.api.call("DELETE", at(what, call.values[name]))
        return [{"deleted": call.values[name]}]

    return run


def _labelled(what: str, name: str, change: str, labels: Sequence[str] = ()) -> Run:
    def run(call: Call) -> Iterable[Row]:
        body: Row = {change: [str(label) for label in labels or call.values["label_ids"]]}
        return [call.api.call("POST", at(what, call.values[name], "modify"), body=body)]

    return run


def _thread_do(action: str) -> Run:
    return lambda call: [call.api.call("POST", at("threads", call.values["thread_id"], action))]


ADD, REMOVE = "addLabelIds", "removeLabelIds"


# ---------- labels ----------


def _label_list(api: Api) -> list[Row]:
    return api.get("/labels").get("labels") or []


def _labels(call: Call) -> Iterable[Row]:
    return call.first(_label_list(call.api))


def _label_get(call: Call) -> Iterable[Row]:
    return [call.api.get(at("labels", call.values["label_id"]))]


def _label_create(call: Call) -> Iterable[Row]:
    values = call.values
    body = {
        "name": values["name"],
        "labelListVisibility": values["in_label_list"],
        "messageListVisibility": values["in_message_list"],
    }
    return [call.api.call("POST", "/labels", body=body)]


# ---------- lookups ----------


def _find_labels(api: Api, text: str, _: Sequence[str]) -> Iterable[Choice]:
    return [(label["id"], label["name"]) for label in _label_list(api) if text.lower() in label["name"].lower()]


def _find_aliases(api: Api, text: str, _: Sequence[str]) -> Iterable[Choice]:
    found = api.get("/settings/sendAs").get("sendAs") or []
    choices = [(alias["sendAsEmail"], _address(alias.get("displayName", ""), alias["sendAsEmail"])) for alias in found]
    return [choice for choice in choices if text.lower() in choice[1].lower()]


def _find_thread_messages(api: Api, text: str, by: Sequence[str]) -> Iterable[Choice]:
    if not by or not by[0]:
        return []
    found = api.get(at("threads", by[0]), {"format": "minimal"}).get("messages") or []
    choices = [(each["id"], unescape(each.get("snippet", "")) or each["id"]) for each in found]
    return [choice for choice in choices if text.lower() in choice[1].lower()]


GMAIL = Integration(
    "https://gmail.googleapis.com/gmail/v1/users/me",
    {
        "message_send": _send,
        "message_reply": _reply,
        "message_get": _message_get,
        "messages": _messages,
        "message_read": _labelled("messages", "message_id", REMOVE, ("UNREAD",)),
        "message_unread": _labelled("messages", "message_id", ADD, ("UNREAD",)),
        "message_label_add": _labelled("messages", "message_id", ADD),
        "message_label_remove": _labelled("messages", "message_id", REMOVE),
        "message_delete": _delete("messages", "message_id"),
        "thread_get": _thread_get,
        "threads": _threads,
        "thread_reply": _reply,
        "thread_label_add": _labelled("threads", "thread_id", ADD),
        "thread_label_remove": _labelled("threads", "thread_id", REMOVE),
        "thread_trash": _thread_do("trash"),
        "thread_untrash": _thread_do("untrash"),
        "thread_delete": _delete("threads", "thread_id"),
        "draft_create": _draft_create,
        "draft_get": _draft_get,
        "drafts": _drafts,
        "draft_delete": _delete("drafts", "draft_id"),
        "label_create": _label_create,
        "label_get": _label_get,
        "labels": _labels,
        "label_delete": _delete("labels", "label_id"),
    },
    {"labels": _find_labels, "aliases": _find_aliases, "thread_messages": _find_thread_messages},
    asks={"message_ask": _message_ask},
)
