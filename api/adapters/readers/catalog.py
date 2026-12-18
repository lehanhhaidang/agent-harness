"""`ReaderCatalog`: the readers this install offers.

The built-in reader is always there; Docling and Unstructured join when the operator sets their
URLs (and runs their compose profiles).
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from threading import Lock

import httpx

from adapters.readers.builtin import BuiltinReader
from adapters.readers.docling_reader import DoclingReader, DoclingSettings
from adapters.readers.unstructured_reader import UnstructuredReader
from enums.knowledge import ReaderKind
from services.ingestion.contracts import DocumentReader, ReaderStatus

UPLOAD_TIMEOUT_SECONDS = 120.0
STATUS_CACHE_TTL_SECONDS = 30.0


@dataclass(frozen=True, slots=True)
class OptionalReaders:
    """Operator settings for the optional readers. None URLs mean not installed."""

    docling_url: str | None = None
    docling_api_key: str | None = None
    docling_ocr_languages: Sequence[str] = ()
    docling_ocr_preset: str | None = None
    docling_timeout_seconds: int = 1800
    unstructured_url: str | None = None
    unstructured_api_key: str | None = None
    unstructured_languages: Sequence[str] = ()
    unstructured_timeout_seconds: int = 900


class ReaderRegistry:
    def __init__(
        self,
        readers: dict[ReaderKind, DocumentReader],
        *,
        status_ttl_seconds: float = STATUS_CACHE_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._readers = dict(readers)
        self._status_ttl_seconds = status_ttl_seconds
        self._clock = clock
        self._lock = Lock()
        self._cached_statuses: tuple[float, tuple[ReaderStatus, ...]] | None = None

    def find(self, kind: ReaderKind) -> DocumentReader | None:
        return self._readers.get(kind)

    def is_configured(self, kind: ReaderKind) -> bool:
        return kind in self._readers

    def statuses(self) -> list[ReaderStatus]:
        """Every reader kind: whether it is installed and whether it recently answered."""
        now = self._clock()
        with self._lock:
            cached = self._cached_statuses
            if cached is not None and now - cached[0] < self._status_ttl_seconds:
                return list(cached[1])
        fresh = tuple(self._probe_statuses())
        with self._lock:
            self._cached_statuses = (self._clock(), fresh)
        return list(fresh)

    def _probe_statuses(self) -> list[ReaderStatus]:
        result = []
        for kind in ReaderKind:
            reader = self._readers.get(kind)
            probe = getattr(reader, "reachable", None)
            reachable = reader is not None and (probe is None or bool(probe()))
            result.append(ReaderStatus(kind=kind, configured=reader is not None, reachable=reachable))
        return result


def build_reader_registry(optional: OptionalReaders | None = None) -> ReaderRegistry:
    optional = optional or OptionalReaders()
    readers: dict[ReaderKind, DocumentReader] = {ReaderKind.BUILTIN: BuiltinReader()}
    if optional.docling_url:
        readers[ReaderKind.DOCLING] = DoclingReader(
            httpx.Client(timeout=UPLOAD_TIMEOUT_SECONDS),
            DoclingSettings(
                base_url=optional.docling_url,
                api_key=optional.docling_api_key,
                ocr_languages=optional.docling_ocr_languages,
                ocr_preset=optional.docling_ocr_preset,
                timeout_seconds=optional.docling_timeout_seconds,
            ),
        )
    if optional.unstructured_url:
        readers[ReaderKind.UNSTRUCTURED] = UnstructuredReader(
            httpx.Client(timeout=optional.unstructured_timeout_seconds),
            optional.unstructured_url,
            optional.unstructured_api_key,
            optional.unstructured_languages,
        )
    return ReaderRegistry(readers)
