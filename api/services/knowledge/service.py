"""Knowledge base and document use cases. Every admin (owner or admin) may manage them.

Uploading stores the bytes first, then records the document; if recording fails, the stored
bytes are removed. Indexing is queued after the write commits: on upload, on request, and for
every document when the embedding model or chunk sizes change. Deleting removes the rows first
and the bytes after the commit, so a crash in between leaves at worst an unreferenced file,
never a row pointing at nothing.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from enums.providers import EmbeddingAvailability
from libs.caller import AdminCaller
from services.apps.contracts import RoleId
from services.files.contracts import Upload
from services.files.service import FileService
from services.ingestion.contracts import ReaderStatus
from services.knowledge.contracts import (
    DocumentId,
    DocumentRecord,
    EmbeddingProviders,
    ExternalKnowledgeBaseError,
    FileId,
    IndexQueue,
    InvalidKnowledgeSettingsError,
    KnowledgeBaseId,
    KnowledgeBaseRecord,
    KnowledgeBaseSettings,
    KnowledgeStore,
    NewDocument,
    PendingFile,
    ReaderAvailability,
    RoleOption,
    SegmentId,
    SegmentPage,
    SegmentRecord,
)
from services.knowledge.validation import check_settings

MAX_PAGE_SIZE = 100


@dataclass(frozen=True, slots=True)
class KnowledgeService:
    store: KnowledgeStore
    files: FileService
    embeddings: EmbeddingProviders
    index_queue: IndexQueue
    readers: ReaderAvailability

    # ---------- knowledge bases ----------

    def create(self, caller: AdminCaller, settings: KnowledgeBaseSettings) -> KnowledgeBaseRecord:
        """New knowledge bases grant no roles: nobody reads them until an admin says who may."""
        return self.store.create_knowledge_base(caller.workspace_id, self._checked(caller, settings))

    def list_knowledge_bases(self, caller: AdminCaller) -> list[KnowledgeBaseRecord]:
        return self.store.list_knowledge_bases(caller.workspace_id)

    def get(self, caller: AdminCaller, kb_id: KnowledgeBaseId) -> KnowledgeBaseRecord:
        return self.store.get_knowledge_base(caller.workspace_id, kb_id)

    def update(
        self, caller: AdminCaller, kb_id: KnowledgeBaseId, settings: KnowledgeBaseSettings
    ) -> KnowledgeBaseRecord:
        """The chunking mode cannot change: existing segments were cut by it.

        Changing the embedding re-queues every document.
        """
        checked = self._checked(caller, settings)
        current = self.store.get_knowledge_base(caller.workspace_id, kb_id)
        if (checked.external is None) != (current.settings.external is None):
            raise InvalidKnowledgeSettingsError("A knowledge base cannot switch between internal and external.")
        if checked.chunking.mode is not current.settings.chunking.mode:
            raise InvalidKnowledgeSettingsError("The chunking mode cannot change. Create a new knowledge base instead.")
        updated = self.store.update_knowledge_base(caller.workspace_id, kb_id, checked)
        if (current.settings.embedding, current.settings.chunking) != (checked.embedding, checked.chunking):
            for document in self.store.list_documents(caller.workspace_id, kb_id):
                self.index_queue.enqueue(caller.workspace_id, kb_id, document.id)
        return updated

    def delete(self, caller: AdminCaller, kb_id: KnowledgeBaseId) -> None:
        removed = self.store.delete_knowledge_base(caller.workspace_id, kb_id)
        self.files.delete(removed.keys)

    def set_roles(self, caller: AdminCaller, kb_id: KnowledgeBaseId, role_ids: Sequence[RoleId]) -> KnowledgeBaseRecord:
        return self.store.set_knowledge_base_roles(caller.workspace_id, kb_id, _unique(role_ids))

    def grant_roles(
        self, caller: AdminCaller, kb_id: KnowledgeBaseId, role_ids: Sequence[RoleId]
    ) -> KnowledgeBaseRecord:
        """Let more roles read the knowledge base without removing any it has, so an app page can
        grant its own roles without touching other apps' grants (spec UI-01, knowledge)."""
        return self.store.grant_knowledge_base_roles(caller.workspace_id, kb_id, _unique(role_ids))

    def reader_statuses(self, caller: AdminCaller) -> list[ReaderStatus]:
        """Which readers this install offers and whether they answer, for choosing a knowledge base's reader."""
        del caller
        return self.readers.statuses()

    def role_options(self, caller: AdminCaller) -> list[RoleOption]:
        return self.store.list_role_options(caller.workspace_id)

    def _checked(self, caller: AdminCaller, settings: KnowledgeBaseSettings) -> KnowledgeBaseSettings:
        """Validate settings without network calls.

        The reader must be installed; an embedding provider must have a plugin and saved credentials.
        """
        checked = check_settings(settings)
        if not self.readers.is_configured(checked.reader):
            raise InvalidKnowledgeSettingsError(f"The {checked.reader.value} reader is not installed on this server.")
        provider = checked.embedding.provider
        if provider is None:
            return checked
        availability = self.embeddings.availability(caller.workspace_id, provider)
        if availability is EmbeddingAvailability.UNSUPPORTED:
            raise InvalidKnowledgeSettingsError(f"{provider} cannot create embeddings.")
        if availability is EmbeddingAvailability.NOT_CONFIGURED:
            raise InvalidKnowledgeSettingsError(f"Save the {provider} credentials before using it for embeddings.")
        return checked

    # ---------- documents ----------

    def upload(self, caller: AdminCaller, kb_id: KnowledgeBaseId, upload: Upload) -> DocumentRecord:
        """Raises the `FilesError` subtypes of the upload checks, `KnowledgeBaseNotFoundError`, or
        `ExternalKnowledgeBaseError`."""
        if self.store.get_knowledge_base(caller.workspace_id, kb_id).settings.external is not None:
            raise ExternalKnowledgeBaseError
        stored = self.files.store_upload(caller, upload)
        document = NewDocument(file=stored, name=_document_name(upload.filename), created_by=caller.account_id)
        try:
            record = self.store.add_document(caller.workspace_id, kb_id, document)
        except BaseException:
            self.files.delete([stored.key])
            raise
        self.index_queue.enqueue(caller.workspace_id, kb_id, record.id)
        return record

    def upload_file(self, caller: AdminCaller, upload: Upload) -> PendingFile:
        """Store a file for a knowledge base that does not exist yet (the wizard's first step).

        Raises the `FilesError` subtypes of the upload checks. Until `add_documents` uses it, or
        `discard_file` removes it, the file is pending.
        """
        stored = self.files.store_upload(caller, upload)
        try:
            return self.store.add_pending_file(
                caller.workspace_id, replace(stored, filename=_document_name(upload.filename)), caller.account_id
            )
        except BaseException:
            self.files.delete([stored.key])
            raise

    def discard_file(self, caller: AdminCaller, file_id: FileId) -> None:
        """Raises `PendingFileNotFoundError`, also for a file a document already uses."""
        self.files.delete(self.store.delete_pending_file(caller.workspace_id, file_id).keys)

    def add_documents(
        self, caller: AdminCaller, kb_id: KnowledgeBaseId, file_ids: Sequence[FileId]
    ) -> list[DocumentRecord]:
        """Turn pending files into documents of `kb_id` and queue them, all or nothing.

        Raises `KnowledgeBaseNotFoundError`, `ExternalKnowledgeBaseError`, or `PendingFileNotFoundError`.
        """
        if self.store.get_knowledge_base(caller.workspace_id, kb_id).settings.external is not None:
            raise ExternalKnowledgeBaseError
        records = self.store.add_documents_from_files(caller.workspace_id, kb_id, _unique(file_ids), caller.account_id)
        for record in records:
            self.index_queue.enqueue(caller.workspace_id, kb_id, record.id)
        return records

    def reindex_document(self, caller: AdminCaller, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> DocumentRecord:
        """Queue the document for indexing again, also when nothing changed (for example after a failure)."""
        record = self.store.requeue_document(caller.workspace_id, kb_id, doc_id)
        self.index_queue.enqueue(caller.workspace_id, kb_id, doc_id)
        return record

    def list_documents(self, caller: AdminCaller, kb_id: KnowledgeBaseId) -> list[DocumentRecord]:
        return self.store.list_documents(caller.workspace_id, kb_id)

    def get_document(self, caller: AdminCaller, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> DocumentRecord:
        return self.store.get_document(caller.workspace_id, kb_id, doc_id)

    def set_document_enabled(
        self, caller: AdminCaller, kb_id: KnowledgeBaseId, doc_id: DocumentId, enabled: bool
    ) -> DocumentRecord:
        return self.store.set_document_enabled(caller.workspace_id, kb_id, doc_id, enabled)

    def set_document_roles(
        self, caller: AdminCaller, kb_id: KnowledgeBaseId, doc_id: DocumentId, role_ids: Sequence[RoleId]
    ) -> DocumentRecord:
        """Empty `role_ids`: the document inherits its knowledge base's roles."""
        return self.store.set_document_roles(caller.workspace_id, kb_id, doc_id, _unique(role_ids))

    def delete_document(self, caller: AdminCaller, kb_id: KnowledgeBaseId, doc_id: DocumentId) -> None:
        removed = self.store.delete_document(caller.workspace_id, kb_id, doc_id)
        self.files.delete(removed.keys)

    # ---------- segments ----------

    def list_segments(
        self, caller: AdminCaller, kb_id: KnowledgeBaseId, doc_id: DocumentId, offset: int, limit: int
    ) -> SegmentPage:
        page_size = max(1, min(limit, MAX_PAGE_SIZE))
        return self.store.list_segments(caller.workspace_id, kb_id, doc_id, max(0, offset), page_size)

    def set_segment_enabled(
        self,
        caller: AdminCaller,
        kb_id: KnowledgeBaseId,
        doc_id: DocumentId,
        segment_id: SegmentId,
        enabled: bool,
    ) -> SegmentRecord:
        return self.store.set_segment_enabled(caller.workspace_id, kb_id, doc_id, segment_id, enabled)


def _unique[T](items: Sequence[T]) -> list[T]:
    return list(dict.fromkeys(items))


def _document_name(filename: str) -> str:
    """The uploaded name without any path the browser sent, at most 255 characters."""
    name = filename.replace("\\", "/").rsplit("/", 1)[-1].strip() or "untitled"
    return name[:255]
