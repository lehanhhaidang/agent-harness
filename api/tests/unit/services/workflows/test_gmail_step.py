"""Gmail's operations (spec W11-06)."""

from base64 import urlsafe_b64decode, urlsafe_b64encode
from email import message_from_bytes, policy
from email.message import EmailMessage
from typing import Any

import pytest

from enums.workflows import NodeType
from services.workflows.run_contracts import NodeFailedError
from services.workflows.service_steps import lookup_options
from tests.unit.services.workflows.test_service_steps import FILE_ID, Page, Web, run

LABELS = {"labels": [{"id": "INBOX", "name": "INBOX"}, {"id": "L1", "name": "News"}]}
LONG_ID = f"<{'A' * 80}@eurprd04.prod.outlook.com>"
HEADERS = [
    {"name": "Subject", "value": "Hỏi giá"},
    {"name": "Message-ID", "value": LONG_ID},
    {"name": "References", "value": "<first@x>"},
    {"name": "From", "value": '"Lan, Ngô" <lan@x.vn>'},
    {"name": "To", "value": "Me <me@x.vn>, Bo <bo@x.vn>"},
]
FOUND = {"id": "m1", "threadId": "t1", "payload": {"headers": HEADERS}}
SENT = {"id": "m2", "threadId": "t1", "labelIds": ["SENT"]}


def gmail(answers: dict[str, Any], scope: dict[str, Any] | None = None, **settings: Any) -> tuple[Web, list[Any]]:
    web = Web(answers)
    return web, run(NodeType.GMAIL, web, scope, **settings)


def mail(sent: Any) -> EmailMessage:
    raw = sent["raw"]
    parsed = message_from_bytes(urlsafe_b64decode(raw + "=" * (-len(raw) % 4)), policy=policy.default)
    assert isinstance(parsed, EmailMessage)
    return parsed


def raw(mail: EmailMessage | bytes) -> str:
    return urlsafe_b64encode(mail if isinstance(mail, bytes) else mail.as_bytes()).decode().rstrip("=")


def test_sending_a_mail() -> None:
    answers = {"/messages/send": SENT, "/profile": {"emailAddress": "me@x.vn"}}
    web, out = gmail(
        answers,
        {"s": {"items": [{"json": {"file": {"file_id": FILE_ID}}}]}, "who": "a@x.vn"},
        operation="message_send",
        to="{{who}}, Bình <b@x.vn>",
        bcc="c@x.vn",
        subject="Báo cáo\r\nBcc: evil@x.vn",
        body="<b>Chào</b>",
        sender_name="Tôi",
        files="{{s.items}}",
    )
    sent = mail(web.sent[-1][3])
    assert (sent["to"], sent["bcc"], sent["from"]) == ("a@x.vn, Bình <b@x.vn>", "c@x.vn", "Tôi <me@x.vn>")
    assert sent["subject"] == "Báo cáo Bcc: evil@x.vn"
    body = sent.get_body()
    assert body is not None
    assert (body.get_content_type(), body.get_content().strip()) == ("text/html", "<b>Chào</b>")
    assert [(part.get_filename(), part.get_content()) for part in sent.iter_attachments()] == [("báo.png", b"PNG")]
    assert out == [SENT]


@pytest.mark.parametrize("to", ["nobody", "a@x.vn, b", "a b@x.vn"])
def test_an_address_that_is_none(to: str) -> None:
    with pytest.raises(NodeFailedError, match="invalid_value"):
        gmail({}, operation="message_send", to=to, subject="s", body="b")


@pytest.mark.parametrize(
    ("settings", "to"),
    [
        ({}, '"Lan, Ngô" <lan@x.vn>, Bo <bo@x.vn>'),
        ({"answer_to": "sender"}, '"Lan, Ngô" <lan@x.vn>'),
        ({"answer_to": "recipients"}, "Bo <bo@x.vn>"),
    ],
)
def test_a_reply_goes_into_its_thread(settings: dict[str, Any], to: str) -> None:
    answers = {"/messages/m1": FOUND, "/profile": {"emailAddress": "ME@x.vn"}, "/messages/send": SENT}
    web, _ = gmail(answers, operation="message_reply", message_id="m1", body="ok", body_type="text", **settings)
    sent = mail(web.sent[-1][3])
    assert (web.sent[-1][3]["threadId"], sent["subject"], sent["to"]) == ("t1", "Hỏi giá", to)
    assert (sent["in-reply-to"], sent["references"]) == (LONG_ID, f"<first@x> {LONG_ID}")


def test_a_reply_answers_the_reply_address() -> None:
    headers = [*HEADERS, {"name": "Reply-To", "value": "desk@x.vn"}]
    answers = {"/messages/m1": {**FOUND, "payload": {"headers": headers}}, "/profile": {"emailAddress": "me@x.vn"}}
    settings = {"thread_id": "t1", "message_id": "m1", "body": "ok", "answer_to": "sender"}
    web, _ = gmail({**answers, "/messages/send": SENT}, operation="thread_reply", **settings)
    assert mail(web.sent[-1][3])["to"] == "desk@x.vn"


def test_a_short_view_of_messages() -> None:
    lists = [Page({"messages": [{"id": "m1"}], "nextPageToken": "n"}), Page({"messages": [{"id": "m1"}]})]
    one = {**FOUND, "labelIds": ["L1"], "internalDate": "1767225600000", "snippet": "Tom &amp; Jerry"}
    web, rows = gmail(
        {"/users/me/messages": lists, "/messages/m1": one, "/labels": LABELS},
        operation="messages",
        all=True,
        query="has:attachment",
        sender="lan@x.vn",
        read_status="unread",
        after="2026-01-01",
        label_ids="INBOX, L1",
    )
    assert web.asked[0] == [
        ("q", "has:attachment from:lan@x.vn is:unread after:1767225600"),
        ("labelIds", "INBOX"),
        ("labelIds", "L1"),
        ("maxResults", "500"),
    ]
    assert ("pageToken", "n") in next(asked for asked in web.asked[1:] if ("maxResults", "500") in asked)
    assert len(rows) == 2
    assert rows[0] == {
        "id": "m1",
        "thread_id": "t1",
        "labels": [{"id": "L1", "name": "News"}],
        "snippet": "Tom & Jerry",
        "size": None,
        "date": "2026-01-01T00:00:00Z",
        "subject": "Hỏi giá",
        "from": '"Lan, Ngô" <lan@x.vn>',
        "to": "Me <me@x.vn>, Bo <bo@x.vn>",
        "cc": "",
        "bcc": "",
    }


def test_a_whole_mail() -> None:
    made = EmailMessage()
    made["Subject"], made["From"], made["List-Id"] = "Tin", "Lan <lan@x.vn>", "<news.x.vn>"
    made.set_content("chữ")
    made.add_alternative("<p>chữ</p>", subtype="html")
    made.add_attachment(b"%PDF", maintype="application", subtype="pdf", filename="a/b.pdf")
    answers = {"/messages/m1": {"id": "m1", "threadId": "t1", "raw": raw(made)}, "/labels": LABELS}
    _, [row] = gmail(answers, operation="message_get", message_id="m1", simple=False)
    assert (row["text"].strip(), row["html"].strip()) == ("chữ", "<p>chữ</p>")
    assert (row["headers"]["list-id"], row["from"]) == ("<news.x.vn>", "Lan <lan@x.vn>")
    assert row["attachments"] == [{"name": "a/b.pdf", "mime": "application/pdf", "size": 4}]
    assert "files" not in row
    _, [row] = gmail(answers, operation="message_get", message_id="m1", simple=False, download_files=True)
    assert row["files"] == [{"file_id": "f1", "name": "a_b.pdf", "size": 4}]


def test_an_old_japanese_mail_and_one_that_lies_about_its_encoding() -> None:
    head = b"Subject: x\r\nContent-Type: text/plain; charset="
    texts = {b"iso-2022-jp\r\n\r\n" + "日本語".encode("iso-2022-jp"): "日本語", b"no-such\r\n\r\nabc": "abc"}
    for body, text in texts.items():
        answers = {"/messages/m1": {"id": "m1", "raw": raw(head + body)}, "/labels": LABELS}
        _, [row] = gmail(answers, operation="message_get", message_id="m1", simple=False)
        assert row["text"] == text


@pytest.mark.parametrize(
    ("operation", "settings", "method", "path", "body"),
    [
        ("message_delete", {"message_id": "m1"}, "DELETE", "messages/m1", None),
        ("message_read", {"message_id": "m1"}, "POST", "messages/m1/modify", {"removeLabelIds": ["UNREAD"]}),
        ("message_unread", {"message_id": "m1"}, "POST", "messages/m1/modify", {"addLabelIds": ["UNREAD"]}),
        (
            "message_label_add",
            {"message_id": "m1", "label_ids": "A,B"},
            "POST",
            "messages/m1/modify",
            {"addLabelIds": ["A", "B"]},
        ),
        (
            "thread_label_remove",
            {"thread_id": "t1", "label_ids": "A"},
            "POST",
            "threads/t1/modify",
            {"removeLabelIds": ["A"]},
        ),
        ("thread_trash", {"thread_id": "t1"}, "POST", "threads/t1/trash", None),
        ("thread_untrash", {"thread_id": "t1"}, "POST", "threads/t1/untrash", None),
        ("thread_delete", {"thread_id": "t1"}, "DELETE", "threads/t1", None),
        ("draft_delete", {"draft_id": "d1"}, "DELETE", "drafts/d1", None),
        ("label_delete", {"label_id": "L1"}, "DELETE", "labels/L1", None),
        (
            "label_create",
            {"name": "New"},
            "POST",
            "labels",
            {"name": "New", "labelListVisibility": "labelShow", "messageListVisibility": "show"},
        ),
    ],
)
def test_one_call(operation: str, settings: dict[str, Any], method: str, path: str, body: Any) -> None:
    web, _ = gmail({path: b"" if method == "DELETE" else {"id": "x"}}, operation=operation, **settings)
    assert [(web.sent[0][0], web.sent[0][1], web.sent[0][3])] == [(method, f"/gmail/v1/users/me/{path}", body)]


def test_threads() -> None:
    answers = {
        "/threads/t1": {"id": "t1", "historyId": "9", "messages": [FOUND, {**FOUND, "id": "m2"}]},
        "/labels": LABELS,
        "/threads": {"threads": [{"id": "t1", "snippet": "a &lt; b"}]},
    }
    _, [row] = gmail(answers, operation="thread_get", thread_id="t1")
    assert (row["id"], [message["id"] for message in row["messages"]]) == ("t1", ["m1", "m2"])
    _, rows = gmail(answers, operation="thread_get", thread_id="t1", only_messages=True)
    assert [message["id"] for message in rows] == ["m1", "m2"]
    _, rows = gmail(answers, operation="threads")
    assert rows == [{"id": "t1", "snippet": "a < b"}]


def test_a_draft_in_a_thread() -> None:
    answers = {"/threads/t1": {"messages": [{}, FOUND]}, "/drafts": {"id": "d1", "message": SENT}}
    web, _ = gmail(answers, operation="draft_create", subject="Re", body="b", thread_id="t1", from_alias="desk@x.vn")
    message = web.sent[-1][3]["message"]
    assert (message["threadId"], mail(message)["in-reply-to"], mail(message)["from"]) == ("t1", LONG_ID, "desk@x.vn")


def test_drafts() -> None:
    made = EmailMessage()
    made["Subject"] = "Nháp"
    draft = {"id": "d1", "message": {"id": "m1", "raw": raw(made)}}
    answers = {"/drafts/d1": draft, "/drafts": {"drafts": [{"id": "d1"}]}, "/labels": LABELS}
    _, [row] = gmail(answers, operation="drafts")
    assert (row["id"], row["message_id"], row["subject"]) == ("d1", "m1", "Nháp")


def test_lookups() -> None:
    aliases = {"sendAs": [{"sendAsEmail": "me@x.vn"}, {"sendAsEmail": "desk@x.vn", "displayName": "Desk"}]}
    thread = {"messages": [{"id": "m1", "snippet": "hi"}]}
    web: Any = Web({"/labels": LABELS, "/settings/sendAs": aliases, "/threads/t1": thread})
    kind = NodeType.GMAIL
    assert lookup_options(kind, "labels", web, None, "new") == [("L1", "News")]
    assert lookup_options(kind, "aliases", web, None, "") == [("me@x.vn", "me@x.vn"), ("desk@x.vn", "Desk <desk@x.vn>")]
    assert lookup_options(kind, "thread_messages", web, None, "", ["t1"]) == [("m1", "hi")]
    assert lookup_options(kind, "thread_messages", web, None, "", [""]) == []
