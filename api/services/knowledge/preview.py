"""Preview how a pending file would be cut, before a knowledge base exists (the wizard's second step).

Sources: an established platform's indexing estimate reads and splits the file synchronously
with the chosen rules and returns the segment count and the first 10 segments. Nothing is
stored or embedded here; the real indexing runs later in the worker with the same functions.

Invariant: at most `MAX_AT_ONCE` files are read at once, since reading happens in the API's own memory.
"""

from dataclasses import dataclass, field
from threading import BoundedSemaphore

from domain.ingestion.chunking import ParentChunk
from enums.knowledge import ReaderKind
from libs.caller import AdminCaller
from services.ingestion.contracts import ReadError
from services.ingestion.indexing import ReaderCatalog, StoredFiles
from services.ingestion.preparation import prepare
from services.knowledge.contracts import (
    ChunkSettings,
    FileId,
    InvalidKnowledgeSettingsError,
    KnowledgeStore,
    PreviewBusyError,
    UnreadableFileError,
)
from services.knowledge.validation import check_chunking

PREVIEW_CHUNKS = 10
MAX_AT_ONCE = 2
TURN_SECONDS = 5.0


@dataclass(frozen=True, slots=True)
class PreviewChunk:
    position: int
    content: str
    page: int | None
    children: tuple[str, ...] = ()
    """Parent-child only: the child chunks that would be searched."""
    heading: str = ""
    """Path of the chunk's section; empty outside any section."""


@dataclass(frozen=True, slots=True)
class ChunkPreview:
    total_chunks: int
    chunks: tuple[PreviewChunk, ...]
    """The first `PREVIEW_CHUNKS`."""
    char_count: int
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ChunkPreviewService:
    store: KnowledgeStore
    files: StoredFiles
    readers: ReaderCatalog
    turns: BoundedSemaphore = field(default_factory=lambda: BoundedSemaphore(MAX_AT_ONCE))

    def preview(
        self, caller: AdminCaller, file_id: FileId, chunking: ChunkSettings, reader: ReaderKind
    ) -> ChunkPreview:
        """Raises `PendingFileNotFoundError`, `InvalidKnowledgeSettingsError`, `UnreadableFileError`, or
        `PreviewBusyError`.

        Reads synchronously, so an optional reader on a large scan can take a while.
        """
        settings = check_chunking(chunking)
        file = self.store.get_pending_file(caller.workspace_id, file_id)
        document_reader = self.readers.find(reader)
        if document_reader is None:
            raise InvalidKnowledgeSettingsError(f"The {reader.value} reader is not installed on this server.")
        if not self.turns.acquire(timeout=TURN_SECONDS):
            raise PreviewBusyError
        try:
            prepared = prepare(document_reader.read(file.extension, self.files.load(file.key)), settings)
        except ReadError as error:
            raise UnreadableFileError(error.failure.value, error.message) from error
        finally:
            self.turns.release()
        chunks = tuple(
            PreviewChunk(
                position=c.position,
                content=c.content,
                page=c.page,
                children=tuple(k.content for k in c.children) if isinstance(c, ParentChunk) else (),
                heading=c.heading,
            )
            for c in prepared.chunks[:PREVIEW_CHUNKS]
        )
        return ChunkPreview(
            total_chunks=len(prepared.chunks),
            chunks=chunks,
            char_count=prepared.char_count,
            warnings=tuple(w.value for w in prepared.warnings),
        )
