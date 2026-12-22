import time

from redis import Redis

from adapters.locks.redis_graph_lock import RedisGraphLock


def test_one_holder_at_a_time_for_longer_than_the_lock_lives(redis_client: Redis) -> None:
    first, second = RedisGraphLock(redis_client, 0.4), RedisGraphLock(redis_client, 0.4)

    with first.hold() as held:
        assert held
        time.sleep(1)
        with second.hold() as also:
            assert not also
    with second.hold() as free:
        assert free
