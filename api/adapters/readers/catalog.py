"""`ReaderCatalog`: which readers this install offers. Docling and Unstructured join in P1 step 4c."""

from adapters.readers.builtin import BuiltinReader
from enums.knowledge import ReaderKind
from services.ingestion.contracts import DocumentReader


class ReaderRegistry:
    def __init__(self, readers: dict[ReaderKind, DocumentReader]) -> None:
        self._readers = dict(readers)

    def find(self, kind: ReaderKind) -> DocumentReader | None:
        return self._readers.get(kind)


def build_reader_registry() -> ReaderRegistry:
    return ReaderRegistry({ReaderKind.BUILTIN: BuiltinReader()})
