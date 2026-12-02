"""Base class for every task: logs the resource identifiers a task works on."""

import logging
from typing import Any, override

from celery import Task

logger = logging.getLogger(__name__)


class HarnessTask(Task):
    """Tasks pass only identifiers as arguments, so logging the arguments logs the affected resources."""

    @override
    def before_start(self, task_id: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
        logger.info("task %s %s started args=%s kwargs=%s", self.name, task_id, args, kwargs)

    @override
    def on_failure(self, exc: BaseException, task_id: str, args: Any, kwargs: Any, einfo: Any) -> None:
        logger.error("task %s %s failed args=%s kwargs=%s: %s", self.name, task_id, args, kwargs, exc)
