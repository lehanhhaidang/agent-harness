"""A run whose queue message was lost does not stay `queued` forever."""

from datetime import timedelta

from sqlalchemy import update

from libs.clock import utcnow
from models import WorkflowRun
from tests.unit.services.workflows.support import bench, chain, node

START, END = node("start", "start"), node("end", "end", outputs=[])


def test_a_run_whose_queue_message_was_lost_is_queued_again_once_per_interval() -> None:
    b = bench()
    lost, fresh = (b.queued(*chain(START, END)) for _ in range(2))
    with b.sessions.begin() as session:
        session.execute(
            update(WorkflowRun).where(WorkflowRun.id == lost).values(updated_at=utcnow() - timedelta(minutes=10))
        )

    b.service.fire_schedules()
    b.service.fire_schedules()

    assert b.queue.sent == [lost]
    assert fresh not in b.queue.sent
