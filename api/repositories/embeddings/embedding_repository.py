"""SQL implementations of `DocumentEmbeddingCache` and `EmbeddingUsageLedger`. Every statement filters by workspace."""

from collections.abc import Mapping, Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import WorkspaceId
from libs.vectors import pack_vector, unpack_vector
from models import EmbeddingCacheEntry, EmbeddingUsage
from services.embeddings.contracts import UsageEntry, Vector

LOOKUP_CHUNK = 500


class SqlDocumentEmbeddingCache:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def get_many(
        self, workspace_id: WorkspaceId, provider: str, model: str, hashes: Sequence[str]
    ) -> dict[str, Vector]:
        found: dict[str, Vector] = {}
        with self._sessions() as session:
            for start in range(0, len(hashes), LOOKUP_CHUNK):
                rows = session.execute(
                    select(EmbeddingCacheEntry.content_hash, EmbeddingCacheEntry.vector).where(
                        EmbeddingCacheEntry.workspace_id == workspace_id,
                        EmbeddingCacheEntry.provider == provider,
                        EmbeddingCacheEntry.model == model,
                        EmbeddingCacheEntry.content_hash.in_(hashes[start : start + LOOKUP_CHUNK]),
                    )
                )
                found.update((content_hash, unpack_vector(vector)) for content_hash, vector in rows)
        return found

    def put_many(self, workspace_id: WorkspaceId, provider: str, model: str, entries: Mapping[str, Vector]) -> None:
        """Insert entries that do not exist yet. A concurrent writer of the same entry wins quietly."""
        if not entries:
            return
        existing = self.get_many(workspace_id, provider, model, list(entries))
        with self._sessions() as session:
            for content_hash, vector in entries.items():
                if content_hash in existing:
                    continue
                try:
                    with session.begin_nested():
                        session.add(
                            EmbeddingCacheEntry(
                                workspace_id=workspace_id,
                                provider=provider,
                                model=model,
                                content_hash=content_hash,
                                dimension=len(vector),
                                vector=pack_vector(vector),
                            )
                        )
                except IntegrityError:
                    continue
            session.commit()


class SqlEmbeddingUsageLedger:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def record(self, workspace_id: WorkspaceId, entry: UsageEntry) -> None:
        with self._sessions.begin() as session:
            session.add(
                EmbeddingUsage(
                    workspace_id=workspace_id,
                    provider=entry.provider,
                    model=entry.model,
                    purpose=entry.purpose,
                    input_tokens=entry.input_tokens,
                    knowledge_base_id=entry.knowledge_base_id,
                )
            )
