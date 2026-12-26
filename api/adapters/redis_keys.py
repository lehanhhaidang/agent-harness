"""Canonical Redis key prefixes and pub/sub channel names used by infrastructure adapters.

Convention: prefix constants never end with `:`. Use `redis_key(prefix, *parts)` so every key follows
`<namespace>:<entity>:<id...>` uniformly without drift across adapters.
"""

# Auth
AUTH_REFRESH_PREFIX = "auth:refresh"
AUTH_LOGIN_FAILURES_PREFIX = "auth:login_failures"

# Channels (inbound dedup, interactive buttons, resumed deliveries, reload pub/sub)
CHANNEL_SEEN_PREFIX = "channel:seen"
CHANNEL_BUTTON_PREFIX = "channel:btn"
CHANNEL_DELIVERY_PREFIX = "channel:deliver"
CHANNEL_NEW_CONV_PREFIX = "channel:newconv"
CHANNELS_RELOAD_CHANNEL = "channels:reload"

# Chat streams & stop signals
STREAM_RUN_PREFIX = "stream:run"
RUN_STOP_PREFIX = "run:stop"

# Caches & distributed locks
EMBEDDING_QUERY_PREFIX = "embedding:query"
INGESTION_DOCUMENT_LOCK_PREFIX = "ingestion:document"
INGESTION_PROGRESS_PREFIX = "ingestion:progress"
INGESTION_CANCEL_PREFIX = "ingestion:cancel"
INGESTION_LOST_PREFIX = "ingestion:lost"
KNOWLEDGE_GRAPH_LOCK = "knowledge-graph:build"
EVALUATION_LOCK_PREFIX = "evaluation:run"
QUESTION_SET_LOCK_PREFIX = "evaluation:questions"
CHAT_RESUME_LOCK_PREFIX = "chat:resume"
WORKFLOW_REPLY_PREFIX = "workflow:reply"
WORKFLOW_LISTENER_PREFIX = "workflow:listener"
WORKFLOW_RUN_LOCK_PREFIX = "workflow:run"
MCP_SIGN_IN_PREFIX = "mcp:sign-in"
MCP_TOKEN_LOCK_PREFIX = "mcp:token"
HTTP_TOKEN_PREFIX = "http:token"
HTTP_SIGN_IN_PREFIX = "http:sign-in"
HTTP_TOKEN_LOCK_PREFIX = "http:token-lock"


def redis_key(prefix: str, *parts: object) -> str:
    """Join a canonical Redis prefix and identifier segments with `:`."""
    return ":".join((prefix, *(str(part) for part in parts)))
