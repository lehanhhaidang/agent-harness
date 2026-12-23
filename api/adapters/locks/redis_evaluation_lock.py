"""`EvaluationLock` on Redis: one worker at a time works on an evaluation."""

from contextlib import AbstractContextManager

from redis import Redis

from adapters.locks.renewed import renewed_lock
from adapters.redis_keys import EVALUATION_LOCK_PREFIX, redis_key
from services.evaluation.run_contracts import EvaluationId


class RedisEvaluationLock:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    def hold(self, evaluation_id: EvaluationId) -> AbstractContextManager[bool]:
        return renewed_lock(self._redis, redis_key(EVALUATION_LOCK_PREFIX, evaluation_id))
