"""Chat run events on Redis Streams, and run stop flags.

One stream per run (`stream:run:<id>`), one entry per event with a single
`data` field holding the event JSON. Entry ids are the SSE event ids, so a
client resumes with `Last-Event-ID` and never receives an event twice. The
stream expires `retention_seconds` after its last event.
"""

from typing import cast

from redis import Redis
from redis.asyncio import Redis as AsyncRedis

from adapters.redis_keys import RUN_STOP_PREFIX, STREAM_RUN_PREFIX, redis_key
from services.chat.contracts import STREAM_START_POSITION, RunId, StoredEvent
from services.chat.events import RUN_EVENT, RunEvent

MAX_LENGTH = 5000
READ_BATCH = 100

StreamResponse = list[tuple[str, list[tuple[str, dict[str, str]]]]]
"""Shape of XREAD with `decode_responses=True`: [(stream key, [(entry id, fields)])]."""


def _key(run_id: RunId) -> str:
    return redis_key(STREAM_RUN_PREFIX, run_id)


class RedisRunEventStream:
    def __init__(self, redis: Redis, retention_seconds: int) -> None:
        self._redis = redis
        self._retention = retention_seconds

    def position(self, run_id: RunId) -> str:
        latest = self._redis.xrevrange(_key(run_id), count=1)
        return str(latest[0][0]) if latest else STREAM_START_POSITION

    def publish(self, run_id: RunId, event: RunEvent) -> str:
        key = _key(run_id)
        pipeline = self._redis.pipeline()
        pipeline.xadd(key, {"data": RUN_EVENT.dump_json(event).decode()}, maxlen=MAX_LENGTH, approximate=True)
        pipeline.expire(key, self._retention)
        entry_id, _ = pipeline.execute()
        return str(entry_id)

    def read(self, run_id: RunId, after: str, block_ms: int) -> list[StoredEvent]:
        response = cast(StreamResponse, self._redis.xread({_key(run_id): after}, count=READ_BATCH, block=block_ms))
        if not response:
            return []
        (_, entries), *_ = response
        return [
            StoredEvent(event_id=str(entry_id), event=RUN_EVENT.validate_json(fields["data"]))
            for entry_id, fields in entries
        ]


class AsyncRedisRunEventWaiter:
    """Reads a run's events with `redis.asyncio`, so a waiting stream holds no thread."""

    def __init__(self, redis: AsyncRedis) -> None:
        self._redis = redis

    async def wait(self, run_id: RunId, after: str, block_ms: int) -> list[StoredEvent]:
        response = cast(
            StreamResponse, await self._redis.xread({_key(run_id): after}, count=READ_BATCH, block=block_ms)
        )
        if not response:
            return []
        (_, entries), *_ = response
        return [
            StoredEvent(event_id=str(entry_id), event=RUN_EVENT.validate_json(fields["data"]))
            for entry_id, fields in entries
        ]


class RedisStopFlags:
    def __init__(self, redis: Redis, ttl_seconds: int) -> None:
        self._redis = redis
        self._ttl = ttl_seconds

    def request_stop(self, run_id: RunId) -> None:
        self._redis.set(redis_key(RUN_STOP_PREFIX, run_id), "1", ex=self._ttl)

    def is_stop_requested(self, run_id: RunId) -> bool:
        return bool(self._redis.exists(redis_key(RUN_STOP_PREFIX, run_id)))
