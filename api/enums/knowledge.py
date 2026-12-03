"""Enums of knowledge bases, documents, and retrieval settings."""

from enum import StrEnum


class ChunkMode(StrEnum):
    """How documents are split. Fixed per knowledge base."""

    GENERAL = "general"
    PARENT_CHILD = "parent_child"
    """Small child chunks are searched; their parent (a paragraph or the whole document) is returned."""


class ParentMode(StrEnum):
    PARAGRAPH = "paragraph"
    FULL_DOCUMENT = "full_document"


class ReaderKind(StrEnum):
    """Which reader extracts text: built in, or an optional container the operator runs."""

    BUILTIN = "builtin"
    DOCLING = "docling"
    UNSTRUCTURED = "unstructured"


class RetrievalMethod(StrEnum):
    VECTOR = "vector"
    FULL_TEXT = "full_text"
    HYBRID = "hybrid"


class DocumentStatus(StrEnum):
    """Ingestion progress. `QUEUED` also means "needs indexing again" (for example after an embedding change)."""

    QUEUED = "queued"
    PARSING = "parsing"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    READY = "ready"
    ERROR = "error"


class SearchMode(StrEnum):
    """How a knowledge base can be searched, decided by whether it has an embedding model."""

    FULL_TEXT = "full_text"
    HYBRID = "hybrid"
