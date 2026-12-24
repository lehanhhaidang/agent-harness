"""`GenerationLock` on Redis: one worker at a time generates the questions of a set."""

from contextlib import AbstractContextManager

from redis import Redis

from adapters.locks.renewed import renewed_lock
from adapters.redis_keys import QUESTION_SET_LOCK_PREFIX, redis_key
from services.evaluation.run_contracts import QuestionSetId


class RedisGenerationLock:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    def hold(self, set_id: QuestionSetId) -> AbstractContextManager[bool]:
        return renewed_lock(self._redis, redis_key(QUESTION_SET_LOCK_PREFIX, set_id))
