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


class FusionMode(StrEnum):
    """How hybrid retrieval fuses vector and keyword matches."""

    RRF = "rrf"
    """Reciprocal Rank Fusion (scale-invariant across embedding models and chunk lengths)."""
    WEIGHTED = "weighted"
    """Linear weighted sum of cosine similarity and candidate-pool TF-IDF cosine."""


class RetrievalMode(StrEnum):
    """Whether an app retrieves before every answer or lets the agent drive search via tools."""

    AUTOMATIC = "automatic"
    AGENT_DRIVEN = "agent_driven"


class DocumentStatus(StrEnum):
    """Ingestion progress. `QUEUED` also means "needs indexing again" (for example after an embedding change)."""

    PENDING = "pending"
    """Uploaded and stored, waiting for the admin to start indexing."""
    QUEUED = "queued"
    PARSING = "parsing"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    READY = "ready"
    CANCELLED = "cancelled"
    """Stopped by an admin before indexing completed."""
    ERROR = "error"


ACTIVE_DOCUMENT_STATUSES: frozenset[DocumentStatus] = frozenset(
    {
        DocumentStatus.QUEUED,
        DocumentStatus.PARSING,
        DocumentStatus.CHUNKING,
        DocumentStatus.EMBEDDING,
    }
)
"""Statuses where a background indexing job is queued or actively running."""


class SearchMode(StrEnum):
    """How a knowledge base can be searched: by an external service, or locally depending on whether
    it has an embedding model."""

    FULL_TEXT = "full_text"
    HYBRID = "hybrid"
    EXTERNAL = "external"


class IdentityMode(StrEnum):
    """What an external knowledge service is told about who is asking. Chosen per connection by the admin."""

    NONE = "none"
    ID = "id"
    """The host's user id (none for anonymous visitors)."""
    FULL = "full"
    """Also the other verified claims, such as name and email."""


class PropertyType(StrEnum):
    """The type of a document property's values."""

    TEXT = "text"
    NUMBER = "number"
    DATE = "date"
    """A calendar day, stored as `YYYY-MM-DD`."""


class PropertyOperator(StrEnum):
    """How a condition compares a document's property. Which ones fit depends on the property's type."""

    IS = "is"
    IS_NOT = "is_not"
    IN = "in"
    LT = "lt"
    LTE = "lte"
    GT = "gt"
    GTE = "gte"
    EMPTY = "empty"
    NOT_EMPTY = "not_empty"


class GraphStatus(StrEnum):
    """Where a document stands in its knowledge base's graph. No row: not built yet."""

    BUILDING = "building"
    READY = "ready"
    ERROR = "error"
