"""Canonical Celery app, queue, and task names shared across producers, tasks, and worker wiring."""

CELERY_APP_NAME = "harness"
DEFAULT_QUEUE = "default"

TASK_CHAT_RUN = "chat.run"
TASK_CHAT_RESUME = "chat.resume"
TASK_INDEX_DOCUMENT = "knowledge.index_document"
TASK_APPROVALS_EXPIRE = "approvals.expire"
TASK_WORKFLOW_ADVANCE = "workflows.advance"
TASK_WORKFLOW_TICK = "workflows.tick"
TASK_CHANNEL_HANDLE_MESSAGE = "channels.handle_message"
TASK_CHANNEL_HANDLE_BUTTON = "channels.handle_button"
TASK_CHANNEL_DELIVER_RUN = "channels.deliver_run"
