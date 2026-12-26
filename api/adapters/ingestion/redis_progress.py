"""Ephemeral per-document embedding progress on Redis.

Stores `{"done": int, "total": int}` under `ingestion:progress:<doc_id>` with a TTL matching the
document lock, so crashed workers never leave stale progress behind and Postgres never takes
per-batch UPDATE load. Reads use a single `MGET` and silently ignore missing or invalid payloads.
"""

import json
import logging
from collections.abc import Sequence
from typing import cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from redis import Redis
from redis.exceptions import RedisError

from adapters.redis_keys import INGESTION_CANCEL_PREFIX, INGESTION_LOST_PREFIX, INGESTION_PROGRESS_PREFIX, redis_key
from services.knowledge.contracts import DocumentId, IndexingProgress

logger = logging.getLogger(__name__)


class _ProgressPayload(BaseModel):
    model_config = ConfigDict(frozen=True)

    done: int = Field(ge=0)
    total: int = Field(gt=0)


class RedisIndexingProgressStore:
    def __init__(self, redis: Redis, ttl_seconds: int) -> None:
        self._redis = redis
        self._ttl = ttl_seconds

    def set(self, doc_id: DocumentId, done: int, total: int) -> None:
        if total <= 0:
            return
        clamped_done = max(0, min(done, total))
        payload = json.dumps({"done": clamped_done, "total": total})
        try:
            self._redis.setex(redis_key(INGESTION_PROGRESS_PREFIX, doc_id), self._ttl, payload)
        except RedisError:
            logger.warning("could not store indexing progress for document %s", doc_id, exc_info=True)

    def clear(self, doc_id: DocumentId) -> None:
        try:
            self._redis.delete(redis_key(INGESTION_PROGRESS_PREFIX, doc_id))
        except RedisError:
            logger.warning("could not clear indexing progress for document %s", doc_id, exc_info=True)

    def get_many(self, doc_ids: Sequence[DocumentId]) -> dict[DocumentId, IndexingProgress]:
        if not doc_ids:
            return {}
        keys = [redis_key(INGESTION_PROGRESS_PREFIX, doc_id) for doc_id in doc_ids]
        try:
            raw_values = self._redis.mget(keys)
        except RedisError:
            logger.warning("could not read indexing progress for %d documents", len(doc_ids), exc_info=True)
            return {}
        found: dict[DocumentId, IndexingProgress] = {}
        for doc_id, raw in zip(doc_ids, raw_values, strict=True):
            progress = _parse_progress(raw)
            if progress is not None:
                found[doc_id] = progress
        return found


def _parse_progress(raw: bytes | str | None) -> IndexingProgress | None:
    if raw is None:
        return None
    try:
        parsed = _ProgressPayload.model_validate_json(raw)
    except (ValidationError, ValueError):
        return None
    if parsed.done > parsed.total:
        return IndexingProgress(done=parsed.total, total=parsed.total)
    return IndexingProgress(done=parsed.done, total=parsed.total)


class RedisIndexingCancelStore:
    """Cooperative cancellation flags for in-flight document indexing jobs on Redis."""

    def __init__(self, redis: Redis, ttl_seconds: int) -> None:
        self._redis = redis
        self._ttl = ttl_seconds

    def request_cancel(self, doc_id: DocumentId) -> None:
        try:
            self._redis.setex(redis_key(INGESTION_CANCEL_PREFIX, doc_id), self._ttl, "1")
        except RedisError:
            logger.warning("could not store indexing cancel flag for document %s", doc_id, exc_info=True)

    def is_cancelled(self, doc_id: DocumentId) -> bool:
        try:
            return bool(self._redis.exists(redis_key(INGESTION_CANCEL_PREFIX, doc_id)))
        except RedisError:
            logger.warning("could not read indexing cancel flag for document %s", doc_id, exc_info=True)
            return False

    def clear_cancel(self, doc_id: DocumentId) -> None:
        try:
            self._redis.delete(redis_key(INGESTION_CANCEL_PREFIX, doc_id))
        except RedisError:
            logger.warning("could not clear indexing cancel flag for document %s", doc_id, exc_info=True)


class RedisLostWorkerStore:
    """How often the worker indexing a document died, on Redis. Forgotten after `ttl_seconds`."""

    def __init__(self, redis: Redis, ttl_seconds: int) -> None:
        self._redis = redis
        self._ttl = ttl_seconds

    def add(self, doc_id: DocumentId) -> int:
        key = redis_key(INGESTION_LOST_PREFIX, doc_id)
        try:
            lost = int(cast(int, self._redis.incr(key)))
            self._redis.expire(key, self._ttl)
        except RedisError:
            logger.warning("could not count lost workers for document %s", doc_id, exc_info=True)
            return 1
        return lost

    def forget(self, doc_id: DocumentId) -> None:
        try:
            self._redis.delete(redis_key(INGESTION_LOST_PREFIX, doc_id))
        except RedisError:
            logger.warning("could not clear lost workers for document %s", doc_id, exc_info=True)
