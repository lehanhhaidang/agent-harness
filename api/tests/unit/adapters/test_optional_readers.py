"""Docling and Unstructured reader adapters against recorded responses on a mock transport."""

import json
from collections.abc import Callable

import httpx
import pytest

from adapters.readers.catalog import OptionalReaders, ReaderRegistry, build_reader_registry
from adapters.readers.docling_reader import PAGE_BREAK, DoclingReader, DoclingSettings, markdown_to_sections
from adapters.readers.unstructured_reader import UnstructuredReader
from enums.knowledge import ReaderKind
from services.ingestion.contracts import ReadError, ReadFailure

Handler = Callable[[httpx.Request], httpx.Response]


def client(handler: Handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


# ---------- Docling ----------

DOCLING_MARKDOWN = (
    "## Chính sách nghỉ phép\n\nNhân viên được nghỉ 12 ngày.\n\n"
    + PAGE_BREAK
    + "\n\n| 種類 | 日数 |\n|---|---|\n| 有給 | 12 |\n\n"
    + PAGE_BREAK
    + "\n\n员工每年享有十二天带薪年假。"
)


def docling(handler: Handler, *, api_key: str | None = None, timeout: int = 60) -> DoclingReader:
    clock = iter(range(0, 10_000, 10))
    return DoclingReader(
        client(handler),
        DoclingSettings(
            base_url="http://docling:5001/",
            api_key=api_key,
            ocr_languages=("vi", "en"),
            ocr_preset="easyocr",
            timeout_seconds=timeout,
        ),
        clock=lambda: float(next(clock)),
    )


def docling_flow(final_status: str = "success", poll_status: str = "success") -> tuple[Handler, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if path == "/v1/convert/file/async":
            return httpx.Response(200, json={"task_id": "t1", "task_status": "pending"})
        if path == "/v1/status/poll/t1":
            return httpx.Response(200, json={"task_id": "t1", "task_status": poll_status})
        if path == "/v1/result/t1":
            return httpx.Response(200, json={"document": {"md_content": DOCLING_MARKDOWN}, "status": final_status})
        return httpx.Response(404)

    return handler, seen


def test_docling_submits_polls_and_splits_pages() -> None:
    handler, seen = docling_flow()

    document = docling(handler, api_key="secret").read("pdf", b"%PDF-1.7")

    assert [s.page for s in document.sections] == [1, 2, 3]
    assert document.sections[0].text.strip().startswith("## Chính sách nghỉ phép")
    assert "| 有給 | 12 |" in document.sections[1].text
    assert [r.url.path for r in seen] == ["/v1/convert/file/async", "/v1/status/poll/t1", "/v1/result/t1"]
    submit = seen[0]
    assert submit.headers["X-Api-Key"] == "secret"
    body = submit.content.decode("utf-8", "replace")
    assert 'name="files"; filename="document.pdf"' in body
    assert PAGE_BREAK in body
    assert 'name="ocr_lang"' in body
    assert 'name="ocr_preset"' in body


def test_docling_sleeps_when_poll_returns_immediately() -> None:
    statuses = iter(["started", "success"])
    sleeps: list[float] = []
    now = 0.0

    def clock() -> float:
        return now

    def sleep(seconds: float) -> None:
        nonlocal now
        sleeps.append(seconds)
        now += seconds

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1/convert/file/async":
            return httpx.Response(200, json={"task_id": "t1", "task_status": "pending"})
        if path == "/v1/status/poll/t1":
            return httpx.Response(200, json={"task_id": "t1", "task_status": next(statuses)})
        if path == "/v1/result/t1":
            return httpx.Response(200, json={"document": {"md_content": DOCLING_MARKDOWN}, "status": "success"})
        return httpx.Response(404)

    reader = DoclingReader(
        client(handler),
        DoclingSettings(base_url="http://docling:5001/", timeout_seconds=60),
        clock=clock,
        sleep=sleep,
    )
    document = reader.read("pdf", b"%PDF-1.7")

    assert len(document.sections) == 3
    assert sleeps == [5.0]


@pytest.mark.parametrize(
    ("handler", "failure"),
    [
        (docling_flow(poll_status="failure")[0], ReadFailure.UNREADABLE),
        (docling_flow(final_status="failure")[0], ReadFailure.UNREADABLE),
        (lambda request: httpx.Response(503), ReadFailure.SERVICE_UNAVAILABLE),
        (lambda request: httpx.Response(200, content=b"not json"), ReadFailure.SERVICE_UNAVAILABLE),
    ],
    ids=["task-failed", "result-failed", "server-down", "garbage"],
)
def test_docling_failures(handler: Handler, failure: ReadFailure) -> None:
    with pytest.raises(ReadError) as raised:
        docling(handler).read("pdf", b"%PDF-1.7")
    assert raised.value.failure is failure


def test_docling_gives_up_after_its_timeout() -> None:
    handler, _ = docling_flow(poll_status="started")

    with pytest.raises(ReadError) as raised:
        docling(handler, timeout=30).read("pdf", b"%PDF-1.7")
    assert raised.value.failure is ReadFailure.SERVICE_UNAVAILABLE


def test_docling_markdown_without_page_breaks_is_one_section() -> None:
    assert [s.page for s in markdown_to_sections("Một trang.")] == [None]
    assert markdown_to_sections("   ") == []


# ---------- Unstructured ----------

ELEMENTS = [
    {"type": "Title", "text": "Chính sách nghỉ phép", "metadata": {"page_number": 1, "filename": "document.pdf"}},
    {"type": "NarrativeText", "text": "Nhân viên được nghỉ 12 ngày.", "metadata": {"page_number": 1}},
    {"type": "ListItem", "text": "Phép năm", "metadata": {"page_number": 1}},
    {
        "type": "Table",
        "text": "種類 日数 有給 12",
        "metadata": {
            "page_number": 2,
            "text_as_html": "<table><tr><th>種類</th><th>日数</th></tr><tr><td>有給</td><td>12</td></tr></table>",
        },
    },
    {"type": "PageBreak", "text": "", "metadata": {"page_number": 2}},
    {"type": "NarrativeText", "text": "员工每年享有十二天带薪年假。", "metadata": {"page_number": 3}},
]


def unstructured(handler: Handler, api_key: str | None = None) -> UnstructuredReader:
    return UnstructuredReader(client(handler), "http://unstructured:8000", api_key, ("vie", "eng", "chi_sim", "jpn"))


def test_unstructured_groups_elements_by_page_as_markdown() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=ELEMENTS)

    document = unstructured(handler, api_key="k").read("pdf", b"%PDF-1.7")

    assert [s.page for s in document.sections] == [1, 2, 3]
    assert document.sections[0].text == "## Chính sách nghỉ phép\n\nNhân viên được nghỉ 12 ngày.\n\n- Phép năm"
    assert "| 種類 | 日数 |\n| --- | --- |\n| 有給 | 12 |" in document.sections[1].text
    request = seen[0]
    assert request.url.path == "/general/v0/general"
    assert request.headers["unstructured-api-key"] == "k"
    body = request.content.decode("utf-8", "replace")
    assert body.count('name="languages"') == 4
    assert 'name="files"; filename="document.pdf"' in body


@pytest.mark.parametrize(
    ("handler", "failure"),
    [
        (lambda request: httpx.Response(503, json={"detail": "low memory"}), ReadFailure.SERVICE_UNAVAILABLE),
        (lambda request: httpx.Response(422, json={"detail": "bad file"}), ReadFailure.UNREADABLE),
        (lambda request: httpx.Response(200, json=[]), ReadFailure.NO_TEXT),
        (lambda request: httpx.Response(200, content=json.dumps({"x": 1}).encode()), ReadFailure.SERVICE_UNAVAILABLE),
    ],
    ids=["busy", "rejected", "empty", "garbage"],
)
def test_unstructured_failures(handler: Handler, failure: ReadFailure) -> None:
    with pytest.raises(ReadError) as raised:
        unstructured(handler).read("pdf", b"%PDF-1.7")
    assert raised.value.failure is failure


# ---------- catalog ----------


def test_only_configured_readers_are_offered() -> None:
    builtin_only = build_reader_registry()
    both = build_reader_registry(OptionalReaders(docling_url="http://docling:5001", unstructured_url="http://u:8000"))

    assert [(s.kind, s.configured) for s in builtin_only.statuses()] == [
        (ReaderKind.BUILTIN, True),
        (ReaderKind.DOCLING, False),
        (ReaderKind.UNSTRUCTURED, False),
    ]
    assert builtin_only.find(ReaderKind.DOCLING) is None
    assert both.is_configured(ReaderKind.DOCLING)
    assert both.is_configured(ReaderKind.UNSTRUCTURED)


def test_reader_statuses_are_cached_within_ttl() -> None:
    calls = 0

    class _ProbedReader:
        def read(self, extension: str, data: bytes):
            raise NotImplementedError

        def reachable(self) -> bool:
            nonlocal calls
            calls += 1
            return calls == 1

    now = [100.0]
    registry = ReaderRegistry(
        {ReaderKind.BUILTIN: _ProbedReader()},
        status_ttl_seconds=30.0,
        clock=lambda: now[0],
    )

    first = registry.statuses()
    now[0] = 115.0
    second = registry.statuses()
    assert calls == 1
    assert first == second
    assert first[0].reachable is True

    now[0] = 135.0
    refreshed = registry.statuses()
    assert calls == 2
    assert refreshed[0].reachable is False
