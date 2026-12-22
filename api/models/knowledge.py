"""Uploaded files, knowledge bases, their documents and segments, and who may read them.

Read access is stored as ID join tables (`knowledge_base_roles`, `document_roles`) pointing
at `app_roles`. Deleting a role removes its grants. A document with no rows in
`document_roles` inherits its knowledge base's roles; a document with rows is limited to
them, and they must be a subset of the knowledge base's roles.
"""

from uuid import UUID

from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from enums.knowledge import ChunkMode, DocumentStatus, GraphStatus, IdentityMode, ReaderKind
from models.base import IdMixin, TimestampMixin, TypeBase
from models.column_lengths import HASH_LENGTH, MODEL_LENGTH, NAME_LENGTH, PROVIDER_LENGTH, URL_LENGTH
from models.types import EnumText, JSONColumn, LongText, StringUUID

KEY_LENGTH = 512
EXTENSION_LENGTH = 16
EXTERNAL_ID_LENGTH = 512
HEADING_LENGTH = 200


class UploadedFile(IdMixin, TimestampMixin, TypeBase):
    """A stored upload. `storage_key` names the bytes in the file store; `name` is what the user uploaded."""

    __tablename__ = "files"

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    storage_key: Mapped[str] = mapped_column(String(KEY_LENGTH), unique=True)
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    extension: Mapped[str] = mapped_column(String(EXTENSION_LENGTH))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    content_hash: Mapped[str] = mapped_column(String(HASH_LENGTH))
    """SHA-256 of the bytes, hex."""
    created_by: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("accounts.id", ondelete="SET NULL"), default=None
    )


class ExternalKnowledgeApi(IdMixin, TimestampMixin, TypeBase):
    """A connection to an external knowledge service. The API key is encrypted, bound to the workspace."""

    __tablename__ = "external_knowledge_apis"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    endpoint: Mapped[str] = mapped_column(String(URL_LENGTH))
    encrypted_api_key: Mapped[str] = mapped_column(LongText)
    identity_mode: Mapped[IdentityMode] = mapped_column(EnumText(IdentityMode), default=IdentityMode.ID)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=10)
    created_by: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("accounts.id", ondelete="SET NULL"), default=None
    )


class KnowledgeBase(IdMixin, TimestampMixin, TypeBase):
    """`embedding_dimension` is None until the first document is embedded; it is reset when the model changes."""

    __tablename__ = "knowledge_bases"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    description: Mapped[str] = mapped_column(LongText, default="")
    managed: Mapped[str | None] = mapped_column(String(32), default=None)
    """Set on knowledge bases the harness keeps (`setup_agent_guide`, spec P4-03): never listed or edited."""
    chunk_mode: Mapped[ChunkMode] = mapped_column(EnumText(ChunkMode), default=ChunkMode.GENERAL)
    chunk_settings: Mapped[dict] = mapped_column(JSONColumn, default_factory=dict)
    embedding_provider: Mapped[str | None] = mapped_column(String(PROVIDER_LENGTH), default=None)
    embedding_model: Mapped[str | None] = mapped_column(String(MODEL_LENGTH), default=None)
    embedding_dimension: Mapped[int | None] = mapped_column(Integer, default=None)
    reader: Mapped[ReaderKind] = mapped_column(EnumText(ReaderKind), default=ReaderKind.BUILTIN)
    reader_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    retrieval_settings: Mapped[dict] = mapped_column(JSONColumn, default_factory=dict)
    """Legacy unused column; retrieval settings live on callers (app, workflow node, retrieval test)."""
    external_api_id: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("external_knowledge_apis.id", ondelete="RESTRICT"), default=None, index=True
    )
    """Set for an external knowledge base: searched by that service, with no documents of its own."""
    external_knowledge_id: Mapped[str | None] = mapped_column(String(EXTERNAL_ID_LENGTH), default=None)
    property_fields: Mapped[list[dict]] = mapped_column(JSONColumn, default_factory=list, server_default=text("'[]'"))
    """The properties its documents may have: `[{"name": "status", "type": "text"}]`."""


class Document(IdMixin, TimestampMixin, TypeBase):
    __tablename__ = "documents"
    __table_args__ = (Index("ix_documents_workspace_kb_position", "workspace_id", "knowledge_base_id", "position"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    knowledge_base_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("knowledge_bases.id", ondelete="CASCADE"))
    file_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("files.id", ondelete="RESTRICT"), index=True)
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    position: Mapped[int] = mapped_column(Integer)
    status: Mapped[DocumentStatus] = mapped_column(EnumText(DocumentStatus), default=DocumentStatus.QUEUED)
    error: Mapped[str | None] = mapped_column(LongText, default=None)
    content_hash: Mapped[str] = mapped_column(String(HASH_LENGTH), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    segment_count: Mapped[int] = mapped_column(Integer, default=0)
    embedding_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    """Tokens billed to embed this document's last indexing; cache hits add nothing."""
    warnings: Mapped[list[str]] = mapped_column(JSONColumn, default_factory=list, server_default=text("'[]'"))
    """`ReadWarning` values from the last indexing, such as a legacy font or no embedding model."""
    indexed_version: Mapped[str | None] = mapped_column(String(HASH_LENGTH), default=None)
    """Fingerprint of what the last successful indexing used (file, chunking, reader, embedding); None until then."""
    properties: Mapped[dict] = mapped_column(JSONColumn, default_factory=dict, server_default=text("'{}'"))
    """Values of the knowledge base's `property_fields`: `{"status": "active"}`. Searches filter by them."""
    created_by: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("accounts.id", ondelete="SET NULL"), default=None
    )


class Segment(IdMixin, TimestampMixin, TypeBase):
    """A chunk. In parent-child mode, children point at their parent with `parent_id`."""

    __tablename__ = "segments"
    __table_args__ = (Index("ix_segments_workspace_document_position", "workspace_id", "document_id", "position"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    knowledge_base_id: Mapped[UUID] = mapped_column(
        StringUUID, ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("documents.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(LongText)
    content_hash: Mapped[str] = mapped_column(String(HASH_LENGTH))
    char_count: Mapped[int] = mapped_column(Integer)
    page: Mapped[int | None] = mapped_column(Integer, default=None)
    """1-based page in paged formats, for citations; None otherwise."""
    parent_id: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("segments.id", ondelete="CASCADE"), default=None, index=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    heading: Mapped[str] = mapped_column(String(HEADING_LENGTH), default="", server_default="")
    """Path of the section ("Chapter 1 > Leave"), searched and embedded with the content; empty outside any
    section and for documents indexed before headings were kept."""


class KnowledgeGraph(IdMixin, TimestampMixin, TypeBase):
    """A knowledge base's graph settings: one row per base, absent until first saved."""

    __tablename__ = "knowledge_graphs"

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    knowledge_base_id: Mapped[UUID] = mapped_column(
        StringUUID, ForeignKey("knowledge_bases.id", ondelete="CASCADE"), unique=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    provider: Mapped[str | None] = mapped_column(String(PROVIDER_LENGTH), default=None)
    model: Mapped[str | None] = mapped_column(String(MODEL_LENGTH), default=None)
    guidance: Mapped[str] = mapped_column(LongText, default="")


class DocumentGraph(IdMixin, TimestampMixin, TypeBase):
    """A document's place in the graph. `document_id` has no foreign key: the row outlives a deleted document
    until the document is taken out of the graph too."""

    __tablename__ = "document_graphs"

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    knowledge_base_id: Mapped[UUID] = mapped_column(
        StringUUID, ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[UUID] = mapped_column(StringUUID, unique=True)
    status: Mapped[GraphStatus] = mapped_column(EnumText(GraphStatus))
    indexed_version: Mapped[str] = mapped_column(String(HASH_LENGTH))
    """The document's `indexed_version` that was built."""
    settings_version: Mapped[str] = mapped_column(String(HASH_LENGTH))
    segment_ids: Mapped[list[str]] = mapped_column(JSONColumn, default_factory=list)
    """The built passages in order; the engine names a passage by its place here."""
    error: Mapped[str | None] = mapped_column(LongText, default=None)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)


class AppKnowledgeBase(IdMixin, TimestampMixin, TypeBase):
    """A knowledge base an app retrieves from on every question. Both sides are in the same workspace."""

    __tablename__ = "app_knowledge_bases"
    __table_args__ = (UniqueConstraint("app_id", "knowledge_base_id"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"))
    knowledge_base_id: Mapped[UUID] = mapped_column(
        StringUUID, ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True
    )
    filters: Mapped[list[dict]] = mapped_column(JSONColumn, default_factory=list, server_default=text("'[]'"))
    """Conditions on document properties that every search of this base by the app applies."""


class AppRetrievalSettings(IdMixin, TimestampMixin, TypeBase):
    """How an app merges what its knowledge bases find: one row per app, absent until first saved."""

    __tablename__ = "app_retrieval_settings"

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"), unique=True)
    settings: Mapped[dict] = mapped_column(JSONColumn, default_factory=dict)


class WorkspaceUploadLimits(IdMixin, TimestampMixin, TypeBase):
    """A workspace's own upload limits. Absent: suggested defaults. Always clipped to the operator ceiling."""

    __tablename__ = "workspace_upload_limits"

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True)
    max_file_bytes: Mapped[int] = mapped_column(BigInteger)
    allowed_extensions: Mapped[list[str]] = mapped_column(JSONColumn, default_factory=list)
