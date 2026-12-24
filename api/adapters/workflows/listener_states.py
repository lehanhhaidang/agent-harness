"""Where the process that listens leaves how it goes, for the editor (spec W11-07)."""

import json
from dataclasses import asdict
from datetime import datetime

from redis import Redis

from adapters.redis_keys import WORKFLOW_LISTENER_PREFIX, redis_key
from enums.workflows import ListenerStatus
from services.workflows.contracts import WorkflowId
from services.workflows.listeners import ListenerState

KEEP_SECONDS = 60


class RedisListenerStates:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    def put(self, workflow_id: WorkflowId, state: ListenerState) -> None:
        found = {**asdict(state), "since": state.since.isoformat() if state.since else None}
        self._redis.set(redis_key(WORKFLOW_LISTENER_PREFIX, workflow_id), json.dumps(found), ex=KEEP_SECONDS)

    def get(self, workflow_id: WorkflowId) -> ListenerState | None:
        raw = self._redis.get(redis_key(WORKFLOW_LISTENER_PREFIX, workflow_id))
        if not isinstance(raw, str | bytes):
            return None
        found = json.loads(raw)
        return ListenerState(
            status=ListenerStatus(found["status"]),
            since=datetime.fromisoformat(found["since"]) if found["since"] else None,
            code=found["code"],
            detail=found["detail"],
            skipped=found["skipped"],
        )

    def forget(self, workflow_id: WorkflowId) -> None:
        self._redis.delete(redis_key(WORKFLOW_LISTENER_PREFIX, workflow_id))
