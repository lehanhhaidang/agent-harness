"""Pending channel replies against a real Redis (spec P4-14)."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from redis import Redis

from adapters.channels.redis_state import RedisChannelState
from adapters.streams.run_events import RedisRunEventStream
from libs.caller import DeploymentId, WorkspaceId
from services.channels.chat import READ_NOW_MS, PendingChannelDelivery
from services.channels.contracts import ConnectionId
from services.chat.contracts import RunId


def test_a_pending_reply_is_read_claimed_once_and_removed(redis_client: Redis) -> None:
    state, run = RedisChannelState(redis_client), RunId(uuid4())
    pending = PendingChannelDelivery(
        workspace_id=WorkspaceId(uuid4()),
        deployment_id=DeploymentId(uuid4()),
        connection_id=ConnectionId(uuid4()),
        chat_id="42",
        sender_id="42",
        sender_name="Dang",
        sender_username=None,
        read_from="0-0",
    )
    state.store_pending_delivery(run, pending, ttl_seconds=60)
    assert state.get_pending_delivery(run) == pending

    with ThreadPoolExecutor(8) as pool:
        claims = list(pool.map(lambda _: state.claim_delivery(run, "0-0", ttl_seconds=60), range(8)))
    assert claims.count(True) == 1
    assert state.claim_delivery(run, "7-0", ttl_seconds=60)

    assert state.pop_pending_delivery(run) == pending
    assert state.get_pending_delivery(run) is None


def test_reading_a_run_without_events_returns_at_once(redis_client: Redis) -> None:
    assert RedisRunEventStream(redis_client, 60).read(RunId(uuid4()), "0-0", READ_NOW_MS) == []


def test_new_conversation_is_remembered_per_place(redis_client: Redis) -> None:
    state, deployment = RedisChannelState(redis_client), DeploymentId(uuid4())

    state.mark_new_conversation(deployment, "7", "channel:100")

    assert not state.consume_new_conversation(deployment, "7", "private:900")
    assert state.consume_new_conversation(deployment, "7", "channel:100")
    assert not state.consume_new_conversation(deployment, "7", "channel:100")
