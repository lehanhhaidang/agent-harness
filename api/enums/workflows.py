"""Workflow node types, run states, and triggers (spec P4-05)."""

from enum import StrEnum


class NodeType(StrEnum):
    EDIT_FIELDS = "edit_fields"
    DATE_TIME = "date_time"
    SPLIT_OUT = "split_out"
    AGGREGATE = "aggregate"
    SORT = "sort"
    LIMIT = "limit"
    REMOVE_DUPLICATES = "remove_duplicates"
    SUMMARIZE = "summarize"
    MERGE = "merge"
    COMPARE_DATASETS = "compare_datasets"
    CODE = "code"
    HTML = "html"
    MARKDOWN = "markdown"
    XML = "xml"
    HTTP_REQUEST = "http_request"
    EXTRACT_FROM_FILE = "extract_from_file"
    CONVERT_TO_FILE = "convert_to_file"
    DATA_TABLE = "data_table"
    COMPRESSION = "compression"
    RSS_FEED_READ = "rss_feed_read"
    WAIT = "wait"
    EXECUTE_WORKFLOW = "execute_workflow"
    STOP_ERROR = "stop_error"
    NO_OP = "no_op"
    SWITCH = "switch"
    FILTER = "filter"
    START = "start"
    AGENT = "agent"
    LLM = "llm"
    TOOL = "tool"
    KNOWLEDGE = "knowledge"
    CONDITION = "condition"
    FOR_EACH = "for_each"
    LOOP = "loop"
    """Repeat one step until a condition holds, waiting between rounds (spec P4-10)."""
    ASK = "ask"
    """Ask a person: an approval or a question answered in the Approvals inbox."""
    TEMPLATE = "template"
    RESPOND_TO_WEBHOOK = "respond_to_webhook"
    """Answer the webhook call that started the run and is waiting."""
    SEND = "send"
    """Send a message through a channel connection (spec P4-08, part B)."""
    COINGECKO = "coingecko"
    QUICKCHART = "quickchart"
    NOTION = "notion"
    X = "x"
    GOOGLE_SHEETS = "google_sheets"
    GMAIL = "gmail"
    REPLY = "reply"
    """Answer the chat the run came from (spec W10-10)."""
    END = "end"


class Keep(StrEnum):
    """Which items Remove duplicates keeps, compared with earlier runs."""

    SEEN = "seen"
    """Those whose keys were never seen."""
    HIGHER = "higher"
    """Those with a number above every earlier one."""
    LATER = "later"
    """Those with a time after every earlier one."""


class OnBusy(StrEnum):
    """What happens to a chat message while the conversation's earlier one is still worked on."""

    QUEUE = "queue"
    PARALLEL = "parallel"
    SKIP = "skip"


class Effect(StrEnum):
    """What running a node may change outside the run."""

    NONE = "none"
    """Pure computation."""
    READ = "read"
    """Reads from outside or makes a temporary file; running it again is safe."""
    WRITE = "write"
    """Changes something or sends it to someone; running it again may act twice."""


class WorkflowRunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING = "waiting"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    STOPPED = "stopped"
    SKIPPED = "skipped"
    """A scheduled time that started no run; `error_code` says why."""


class NodeRunStatus(StrEnum):
    RUNNING = "running"
    WAITING = "waiting"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"
    STOPPED = "stopped"
    """Still open when its run ended (spec W12)."""


class RunTrigger(StrEnum):
    ERROR = "error"
    MANUAL = "manual"
    TEST = "test"
    """A run of the draft from the canvas."""
    SCHEDULE = "schedule"
    WEBHOOK = "webhook"
    FORM = "form"
    """Someone sent the workflow's public form."""
    AGENT = "agent"
    """An agent called the workflow as a tool (spec W10-02)."""
    API = "api"
    MCP = "mcp"
    """A server called it with an API key, over `/v1` or MCP (spec W10-09)."""
    CHAT = "chat"
    """Someone wrote to the workflow's bot (spec W10-10)."""
    SSE = "sse"
    """An event of the stream the workflow listens to (spec W11-07)."""


class ListenerStatus(StrEnum):
    """How a workflow's connection to its stream of events is."""

    OFF = "off"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    RETRYING = "retrying"


class WorkflowRequestStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    ANSWERED = "answered"
    DECLINED = "declined"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
