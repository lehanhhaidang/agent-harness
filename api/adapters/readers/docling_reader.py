"""`DocumentReader` on docling-serve, asynchronously: submit, poll, fetch.

The synchronous endpoint waits at most `DOCLING_SERVE_MAX_SYNC_WAIT` (120 s by default), too
short for long or scanned documents, so the adapter submits with `/v1/convert/file/async`, polls
`/v1/status/poll/{task_id}` until the task ends, then reads `/v1/result/{task_id}`. Markdown is
requested with a page-break placeholder, so the text splits back into pages with their numbers.
OCR is on; languages come from the operator's settings.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from domain.ingestion.chunking import Section
from libs.outbound_http import HEALTH_CHECK_TIMEOUT_SECONDS
from services.ingestion.contracts import ExtractedDocument, ReadError, ReadFailure

SUBMIT_PATH = "/v1/convert/file/async"
POLL_PATH = "/v1/status/poll/{task_id}"
RESULT_PATH = "/v1/result/{task_id}"
HEALTH_PATH = "/v1/capabilities"
PAGE_BREAK = "<!-- dawkeep-page-break -->"
POLL_WAIT_SECONDS = 5
FINISHED = frozenset({"success", "failure", "partial_success", "skipped"})


@dataclass(frozen=True, slots=True)
class DoclingSettings:
    base_url: str
    api_key: str | None = None
    ocr_languages: Sequence[str] = ()
    ocr_preset: str | None = None
    timeout_seconds: int = 1800


class _Task(BaseModel):
    model_config = ConfigDict(extra="ignore")
    task_id: str
    task_status: str = "pending"


class _Content(BaseModel):
    model_config = ConfigDict(extra="ignore")
    md_content: str | None = None


class _Result(BaseModel):
    model_config = ConfigDict(extra="ignore")
    document: _Content = _Content()
    status: str = ""


class DoclingReader:
    def __init__(
        self,
        client: httpx.Client,
        settings: DoclingSettings,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """`client` carries per-request timeouts; the caller owns and closes it."""
        self._client = client
        self._base_url = settings.base_url.rstrip("/")
        self._headers = {"X-Api-Key": settings.api_key} if settings.api_key else {}
        self._ocr_languages = list(settings.ocr_languages)
        self._ocr_preset = settings.ocr_preset
        self._timeout = settings.timeout_seconds
        self._clock = clock
        self._sleep = sleep

    def read(self, extension: str, data: bytes) -> ExtractedDocument:
        try:
            task = self._submit(extension, data)
            self._wait(task)
            result = self._result(task.task_id)
        except httpx.HTTPError as error:
            raise ReadError(ReadFailure.SERVICE_UNAVAILABLE) from error
        except ValidationError as error:
            raise ReadError(ReadFailure.SERVICE_UNAVAILABLE) from error
        if result.status not in {"success", "partial_success"}:
            raise ReadError(ReadFailure.UNREADABLE)
        sections = markdown_to_sections(result.document.md_content or "")
        if not sections:
            raise ReadError(ReadFailure.NO_TEXT)
        return ExtractedDocument(sections=tuple(sections))

    def reachable(self) -> bool:
        try:
            return self._client.get(
                self._base_url + HEALTH_PATH, headers=self._headers, timeout=HEALTH_CHECK_TIMEOUT_SECONDS
            ).is_success
        except httpx.HTTPError:
            return False

    def _submit(self, extension: str, data: bytes) -> _Task:
        form: dict[str, object] = {
            "to_formats": "md",
            "do_ocr": "true",
            "image_export_mode": "placeholder",
            "md_page_break_placeholder": PAGE_BREAK,
        }
        if self._ocr_languages:
            form["ocr_lang"] = self._ocr_languages
        if self._ocr_preset:
            form["ocr_preset"] = self._ocr_preset
        response = self._client.post(
            self._base_url + SUBMIT_PATH,
            headers=self._headers,
            files={"files": (f"document.{extension}", data)},
            data=form,
        )
        response.raise_for_status()
        return _Task.model_validate_json(response.content)

    def _wait(self, task: _Task) -> None:
        deadline = self._clock() + self._timeout
        status = task.task_status
        while status not in FINISHED:
            started = self._clock()
            if started > deadline:
                raise ReadError(ReadFailure.SERVICE_UNAVAILABLE)
            response = self._client.get(
                self._base_url + POLL_PATH.format(task_id=task.task_id),
                headers=self._headers,
                params={"wait": POLL_WAIT_SECONDS},
                timeout=POLL_WAIT_SECONDS + 30,
            )
            response.raise_for_status()
            status = _Task.model_validate_json(response.content).task_status
            if status not in FINISHED:
                now = self._clock()
                remaining = POLL_WAIT_SECONDS - (now - started)
                if remaining > 0 and now < deadline:
                    self._sleep(min(remaining, deadline - now))
        if status == "failure":
            raise ReadError(ReadFailure.UNREADABLE)

    def _result(self, task_id: str) -> _Result:
        response = self._client.get(self._base_url + RESULT_PATH.format(task_id=task_id), headers=self._headers)
        response.raise_for_status()
        return _Result.model_validate_json(response.content)


def markdown_to_sections(markdown: str) -> list[Section]:
    """One section per page when the placeholder is present, else one section without a page."""
    pages = markdown.split(PAGE_BREAK)
    if len(pages) == 1:
        return [Section(text=markdown)] if markdown.strip() else []
    return [Section(text=page, page=number) for number, page in enumerate(pages, start=1) if page.strip()]
