"""`DocumentReader` on unstructured-api (`POST /general/v0/general`).

The service returns a list of elements (titles, narrative text, list items, tables, ...) with
metadata. Elements are grouped into one section per page when the service reports page numbers
(paged formats), otherwise one section; titles become Markdown headings, list items become list
items, and tables are converted from their HTML form when present. OCR uses the operator's
languages (Tesseract codes).
"""

from collections import defaultdict
from collections.abc import Sequence

import httpx
from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

from adapters.readers.documents import read_html
from adapters.readers.markdown_blocks import heading, list_item
from domain.ingestion.chunking import Section
from libs.outbound_http import HEALTH_CHECK_TIMEOUT_SECONDS
from services.ingestion.contracts import ExtractedDocument, ReadError, ReadFailure

PARTITION_PATH = "/general/v0/general"
HEALTH_PATH = "/healthcheck"


class _Metadata(BaseModel):
    model_config = ConfigDict(extra="ignore")
    page_number: int | None = None
    text_as_html: str | None = None


class _Element(BaseModel):
    model_config = ConfigDict(extra="ignore")
    type: str = ""
    text: str = ""
    metadata: _Metadata = _Metadata()


_ELEMENTS = TypeAdapter(list[_Element])


class UnstructuredReader:
    def __init__(self, client: httpx.Client, base_url: str, api_key: str | None, languages: Sequence[str]) -> None:
        """`client` carries the timeout; the caller owns and closes it."""
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._headers = {"unstructured-api-key": api_key} if api_key else {}
        self._languages = list(languages)

    def read(self, extension: str, data: bytes) -> ExtractedDocument:
        try:
            response = self._client.post(
                self._base_url + PARTITION_PATH,
                headers=self._headers,
                files={"files": (f"document.{extension}", data)},
                data={"strategy": "auto", "languages": self._languages, "output_format": "application/json"},
            )
        except httpx.HTTPError as error:
            raise ReadError(ReadFailure.SERVICE_UNAVAILABLE) from error
        if response.status_code >= 500:
            raise ReadError(ReadFailure.SERVICE_UNAVAILABLE)
        if response.status_code >= 400:
            raise ReadError(ReadFailure.UNREADABLE)
        try:
            elements = _ELEMENTS.validate_json(response.content)
        except ValidationError as error:
            raise ReadError(ReadFailure.SERVICE_UNAVAILABLE) from error
        sections = elements_to_sections(elements)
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


def elements_to_sections(elements: Sequence[_Element]) -> list[Section]:
    pages: dict[int | None, list[str]] = defaultdict(list)
    for element in elements:
        block = _block(element)
        if block:
            pages[element.metadata.page_number].append(block)
    return [Section(text="\n\n".join(blocks), page=page) for page, blocks in sorted(pages.items(), key=_page_order)]


def _block(element: _Element) -> str:
    text = element.text.strip()
    if element.type == "Table" and element.metadata.text_as_html:
        return read_html(element.metadata.text_as_html)[0].text
    if not text:
        return ""
    if element.type == "Title":
        return heading(2, text)
    if element.type == "ListItem":
        return list_item(text)
    return text


def _page_order(item: tuple[int | None, list[str]]) -> int:
    return item[0] if item[0] is not None else 0
