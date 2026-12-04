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
    """How a knowledge base can be searched: by an external service, or locally depending on whether
    it has an embedding model."""

    FULL_TEXT = "full_text"
    HYBRID = "hybrid"
    EXTERNAL = "external"


class IdentityMode(StrEnum):
    """What an external knowledge service is told about who is asking. Chosen per connection by the admin."""

    NONE = "none"
    ID_AND_ROLES = "id_and_roles"
    """The host's user id (none for anonymous visitors) and the caller's role names."""
    FULL = "full"
    """Also the other verified claims, such as name and email."""
