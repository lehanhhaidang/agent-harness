"""Wakes the caller of a webhook that waits for its answer. The answer itself is in the database."""

from redis import Redis
from redis.asyncio import Redis as AsyncRedis

from adapters.redis_keys import WORKFLOW_REPLY_PREFIX, redis_key
from services.workflows.run_contracts import WorkflowRunId

KEEP_SECONDS = 180
"""Longer than any caller waits."""


class RedisReplyBell:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    def __call__(self, run_id: WorkflowRunId) -> None:
        key = redis_key(WORKFLOW_REPLY_PREFIX, run_id)
        with self._redis.pipeline() as pipeline:
            pipeline.rpush(key, "1")
            pipeline.expire(key, KEEP_SECONDS)
            pipeline.execute()


class AsyncRedisReplySignal:
    """A list, not a channel: a signal sent before the caller listens is still there."""

    def __init__(self, redis: AsyncRedis) -> None:
        self._redis = redis

    async def wait(self, run_id: WorkflowRunId, seconds: float) -> None:
        await self._redis.blpop([redis_key(WORKFLOW_REPLY_PREFIX, run_id)], timeout=seconds)
