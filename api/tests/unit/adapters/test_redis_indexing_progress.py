"""Redis indexing progress adapter: write, MGET read, clamping, corrupt payloads, and Redis failures."""

from typing import cast
from uuid import UUID

from redis import Redis
from redis.exceptions import RedisError

from adapters.ingestion.redis_progress import RedisIndexingCancelStore, RedisIndexingProgressStore, RedisLostWorkerStore
from adapters.redis_keys import INGESTION_CANCEL_PREFIX, INGESTION_LOST_PREFIX, INGESTION_PROGRESS_PREFIX, redis_key
from services.knowledge.contracts import DocumentId, IndexingProgress

DOC_A = DocumentId(UUID(int=1))
DOC_B = DocumentId(UUID(int=2))
DOC_C = DocumentId(UUID(int=3))


class FakeRedis:
    def __init__(self, *, fail: bool = False) -> None:
        self.data: dict[str, bytes] = {}
        self.ttls: dict[str, int] = {}
        self.fail = fail

    def setex(self, key: str, ttl: int, value: str) -> None:
        if self.fail:
            raise RedisError("down")
        self.data[key] = value.encode("utf-8")
        self.ttls[key] = ttl

    def delete(self, key: str) -> None:
        if self.fail:
            raise RedisError("down")
        self.data.pop(key, None)

    def mget(self, keys: list[str]) -> list[bytes | None]:
        if self.fail:
            raise RedisError("down")
        return [self.data.get(key) for key in keys]

    def incr(self, key: str) -> int:
        if self.fail:
            raise RedisError("down")
        self.data[key] = str(int(self.data.get(key, b"0")) + 1).encode()
        return int(self.data[key])

    def expire(self, key: str, ttl: int) -> None:
        self.ttls[key] = ttl

    def exists(self, key: str) -> int:
        if self.fail:
            raise RedisError("down")
        return int(key in self.data)


def test_set_get_many_and_clear_round_trip() -> None:
    fake = FakeRedis()
    store = RedisIndexingProgressStore(cast(Redis, fake), ttl_seconds=1800)

    store.set(DOC_A, 120, 500)
    store.set(DOC_B, 700, 500)  # clamped to total
    assert fake.ttls[redis_key(INGESTION_PROGRESS_PREFIX, DOC_A)] == 1800

    found = store.get_many([DOC_A, DOC_B, DOC_C])
    assert found == {
        DOC_A: IndexingProgress(done=120, total=500),
        DOC_B: IndexingProgress(done=500, total=500),
    }

    store.clear(DOC_A)
    assert store.get_many([DOC_A]) == {}


def test_corrupt_or_invalid_payloads_are_ignored() -> None:
    fake = FakeRedis()
    fake.data[redis_key(INGESTION_PROGRESS_PREFIX, DOC_A)] = b"not-json"
    fake.data[redis_key(INGESTION_PROGRESS_PREFIX, DOC_B)] = b'{"done": -1, "total": 0}'
    store = RedisIndexingProgressStore(cast(Redis, fake), ttl_seconds=60)

    assert store.get_many([DOC_A, DOC_B]) == {}


def test_redis_errors_degrade_gracefully() -> None:
    store = RedisIndexingProgressStore(cast(Redis, FakeRedis(fail=True)), ttl_seconds=60)

    store.set(DOC_A, 1, 2)
    store.clear(DOC_A)
    assert store.get_many([DOC_A]) == {}


def test_cancel_store_round_trip_and_redis_error_fallback() -> None:
    fake = FakeRedis()
    cancels = RedisIndexingCancelStore(cast(Redis, fake), ttl_seconds=900)

    assert not cancels.is_cancelled(DOC_A)
    cancels.request_cancel(DOC_A)
    assert cancels.is_cancelled(DOC_A)
    assert fake.ttls[redis_key(INGESTION_CANCEL_PREFIX, DOC_A)] == 900
    cancels.clear_cancel(DOC_A)
    assert not cancels.is_cancelled(DOC_A)

    broken = RedisIndexingCancelStore(cast(Redis, FakeRedis(fail=True)), ttl_seconds=900)
    broken.request_cancel(DOC_A)
    assert not broken.is_cancelled(DOC_A)
    broken.clear_cancel(DOC_A)


def test_lost_workers_are_counted_per_document_and_forgotten() -> None:
    fake = FakeRedis()
    store = RedisLostWorkerStore(cast(Redis, fake), ttl_seconds=60)

    assert [store.add(DOC_A), store.add(DOC_A), store.add(DOC_B)] == [1, 2, 1]
    assert fake.ttls[redis_key(INGESTION_LOST_PREFIX, DOC_A)] == 60

    store.forget(DOC_A)
    assert store.add(DOC_A) == 1


def test_without_redis_a_lost_worker_counts_as_the_first() -> None:
    store = RedisLostWorkerStore(cast(Redis, FakeRedis(fail=True)), ttl_seconds=60)

    store.forget(DOC_A)
    assert store.add(DOC_A) == 1
