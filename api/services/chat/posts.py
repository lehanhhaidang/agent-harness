"""Messages the agent adds to a conversation without being asked (spec W10-03b)."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from libs.caller import WorkspaceId
from services.chat.contracts import ConversationId, RunId


class PostStore(Protocol):
    def post(self, workspace_id: WorkspaceId, conversation_id: ConversationId, message_id: RunId, text: str) -> bool:
        """Add a finished message without a question; the same `message_id` again adds nothing, and so does a
        conversation that is gone. True when the conversation is in a chat app, which must be sent the message."""
        ...


@dataclass(frozen=True, slots=True)
class ConversationPosts:
    store: PostStore
    deliver: Callable[[RunId], None]
    """Queues sending the message to the chat app. Repeats are sent once."""

    def post(self, workspace_id: WorkspaceId, conversation_id: UUID, message_id: UUID, text: str) -> None:
        """Safe to repeat with the same `message_id`."""
        if self.store.post(workspace_id, ConversationId(conversation_id), RunId(message_id), text):
            self.deliver(RunId(message_id))
