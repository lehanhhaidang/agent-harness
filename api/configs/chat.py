"""Chat streaming settings. Values are suggested defaults."""

from pydantic import Field
from pydantic_settings import BaseSettings


class ChatSettings(BaseSettings):
    CHAT_STREAM_RETENTION_SECONDS: int = Field(
        default=600, gt=0, description="How long a run's events stay in Redis after its last event."
    )
    CHAT_SSE_PING_SECONDS: int = Field(default=10, gt=0, description="Heartbeat interval of the chat event stream.")
    CHAT_SSE_IDLE_TIMEOUT_SECONDS: int = Field(
        default=300, gt=0, description="Close the event stream after this long without an event from the worker."
    )
