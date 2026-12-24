# Chat streaming contract

How a chat run reaches the widget and the headless `/v1` API. The run executes in a worker; the API only relays events.

## Flow

1. The widget sends `POST /widget/api/chat` (bearer widget token) with the conversation id (or none for a new one) and the question.
2. The API validates the caller, creates the message row (status `pending`), and creates the run id.
3. The API records the current tail of `stream:run:{run_id}` (`XREVRANGE … COUNT 1`, or `0-0` when empty) as the read position.
4. The API starts reading from that position, then enqueues the `chat_run` Celery task. The enqueue is idempotent per run id. Reading starts before the task, so no early event is lost.
5. The response is an SSE stream that relays every event from the Redis stream until a terminal event or `input_required`.

The same flow serves `POST /v1/chat/messages`. With `response_mode: "streaming"` it returns the same SSE stream. With `"blocking"` (the default) the API waits for the same events, up to the wait set in **Settings > Limits** (`blocking_timeout_seconds`), and answers with JSON instead.

Waiting is `async`: the relay and the blocking wait read Redis through `redis.asyncio`, so a waiting caller holds no thread (FastAPI runs plain `def` handlers in a threadpool: https://fastapi.tiangolo.com/async/). Database work, such as admission and creating the run, runs in that threadpool through `run_in_threadpool`. The shared code is `api/controllers/chat_stream.py`.

## Redis stream

- Key: `stream:run:{run_id}`. Each event is one `XADD` entry with a single `data` field holding the JSON event.
- `XADD … MAXLEN ~ 5000`, and the key's TTL (default 600 s) is refreshed on every event.
- The Redis entry id is the SSE `id`, so a client that reconnects with `Last-Event-ID` resumes with `XREAD` from that id and never receives an event twice.

## SSE framing

```
id: <redis entry id>
event: <event type>
data: <JSON>

```

- `ping` is sent immediately when the stream opens and every 10 seconds of silence. Its data is `{}`; it has no `id` and is never stored in Redis.
- The OpenAPI schema documents these responses as `text/event-stream` whose `data` is the event union (`StreamedEvent`), so the generated client exposes `chat` and `resumeEvents` as SSE calls with typed events. Clients validate each frame on its own: a `ping` or an unknown type is skipped, not an error.
- The stream closes after a terminal event, after `input_required`, or after an idle timeout (default 300 s) with no event from the worker.
- Proxies must not buffer or compress: responses set `Cache-Control: no-cache, no-transform` and `X-Accel-Buffering: no`.

## Event union

Every stored event carries `type`, `run_id`, `conversation_id`, `message_id`, and `created_at` (ISO 8601, UTC). Variants:

| `type` | Extra fields | Terminal |
|---|---|---|
| `run_started` | — | no |
| `retrieval` | `sources`: `position`, `knowledge_base_id`, `document_id`, `document_name`, `segment_id`, `page`, `score`, `excerpt` (first 300 characters) | no |
| `text_delta` | `text` | no |
| `tool_call_started` | `call_id`, `tool`, `label` (the admin's name for the tool, else the title its server gives it, or null) | no |
| `tool_call_finished` | `call_id`, `tool`, `label`, `status` (`succeeded` or `failed`), `error_code` (when failed) | no |
| `input_required` | `requests`: `request_id`, `tool`, `approver` (`admin` or `end_user`), `expires_at`, `label`, `kind` (`approval`, `confirm`, `choose`, `form`); for an approval the end user decides, `arguments` and `descriptions`; for a question, `message`, and `options` with `multiple` (`choose`) or `form` (a JSON Schema) | no, but the stream closes |
| `message_end` | `usage` (`input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens`), `latency_ms` | yes |
| `error` | `code`, `status`, `message` | yes |
| `stopped` | — | yes |

The answer cites knowledge with `[1]`, `[2]`, and so on, in the order it first uses the sources. `retrieval` comes right before the `text_delta` that cites a source for the first time; its `sources` are all sources cited so far, and `position` is the number in the text. Clients replace the list they show. An answer that cites nothing has no `retrieval` event and no sources, and neither has an app that hides sources: its answers carry no markers. Sources are only ever chunks of the app's knowledge bases. Every chunk the model was given is stored on the message for admins either way. `GET /widget/api/runs/{run_id}` returns the same `sources` with the final state, so a widget that lost the stream can still show them.

Tool events carry the tool's name and how the call ended, never its arguments or result: those are stored on the message for admins. Text may arrive before and after tool calls; the stored answer is all text deltas in order. `GET …/runs/{run_id}` and conversation history return `tool_calls` as `{tool, label, status, refusal, position}` only; `position` is the number of characters of the answer written before the call, and `refusal` is `rejected` or `expired` when the call was not approved. Show `label`, not `tool`, which may be an internal name. An app may turn tool activity off (`show_tool_activity`): then no tool events are sent and `tool_calls` is empty, but `input_required` still comes.

Clients must ignore unknown event types instead of failing.

### Waiting for approval

A tool call that needs approval pauses the run (spec P3-07):

1. The message becomes `waiting` and keeps the text so far. `input_required` is published, and the stream closes. This is not the end of the run: a run has exactly one terminal event, and it comes later.
2. Someone decides. For `approver: "end_user"`, the run's own signed-in user calls `POST /widget/api/runs/{run_id}/approvals/{request_id}` (or the same under `/v1`) with `{"decision": "approve" | "reject"}`. For `admin`, an owner or admin decides in the Admin UI.
3. After the last decision, the same run continues: the message is `running` again, and new events follow on the same stream. Open `GET …/runs/{run_id}/events` again with the id of the `input_required` event as `Last-Event-ID`. A call that was not approved shows up as a `tool_call_finished` with `status: "failed"`.

### Answering a question

A tool, or the model through `ask_user`, may ask the person chatting to confirm, choose, or fill a form (spec P4-01). The run pauses exactly as for an approval. The run's own end user answers with `POST /widget/api/runs/{run_id}/inputs/{request_id}` (or the same under `/v1`):

- `{"action": "accept"}` for `confirm`; `{"action": "accept", "content": {"choice": ["<option id>", …]}}` for `choose`; `{"action": "accept", "content": {<field>: <value>, …}}` for `form`;
- `{"action": "decline"}` to say no, `{"action": "cancel"}` to dismiss it. Nobody answering in time counts as `cancel`.
- A form field with `format: "secret"` is entered in a separate dialog, never as a chat message, and posted with the other values. The value goes to the harness at once and is shown nowhere again; the answer reads `"provided"`. Answering a form with a secret field needs a signed-in end user.
- An answer that does not fit gets `422 invalid_input` with `field` and `rule`, and the question stays open. The same endpoint also decides an approval meant for the end user: `accept` approves, `decline` rejects.
- Conversation history returns each message's answered `questions`.

- `GET …/runs/{run_id}` lists what a waiting run waits for in `input_required`, also after its stream expired. A blocking `/v1` request returns `status: "waiting"` with the same field. `GET /v1/runs/{run_id}?response_mode=blocking` then waits for the rest once the decisions are made.
- A client that reads a stream from the start stops at each `input_required` it meets and continues after it.
- When a worker dies while it continues a run, another one starts that part again. Text that was already streamed may then be sent twice; the stored answer holds it once.

### Chats that a workflow answers

A widget or API deployment can belong to a workflow instead of an agent. The events are the same, without tool calls and sources:

- Each message the workflow sends is one `text_delta`; the stored answer joins them with an empty line.
- A question to the person ends the run with `message_end`. The next message in the same conversation answers it, and what the workflow says next is the answer to *that* message.
- A message sent while the workflow still works waits its turn, or gets `rate_limited`, as the admin chose. A workflow that is off answers `not_configured`.
- Stopping a run stops the workflow run behind it.

### Error codes

`error.code` is stable and machine-readable; `message` is safe to show to the end user and never contains provider details or secrets. Codes: `invalid_request` (400), `forbidden` (403), `rate_limited` (429), `model_unavailable` (503), `model_quota_exceeded` (503), `not_configured` (503), `tool_limit_reached` (422: the model called tools past `CHAT_MAX_TOOL_CALLS_PER_RUN`; the message keeps the text and tool calls so far), `context_too_long` (422: the model refused the prompt as too long, also with a shorter history), `workflow_failed` (500: the chat belongs to a workflow and its run failed; `message` is the admin's sentence, and the stored `answer` ends with it), `internal_error` (500).

## Guarantees

- **Exactly one terminal event per run.** If the worker crashes or the task fails, the failure handler publishes `error` with `internal_error`. A whole run, model requests and tool calls together, times out after `CHAT_RUN_TIMEOUT_SECONDS` (default 300), which also ends the run with an error event. One tool call times out after `CHAT_TOOL_TIMEOUT_SECONDS` (default 30); the call fails and the model continues.
- **The message row is the source of truth.** The final answer, status, usage, and latency are written to the database before the terminal event is published.

## Stop

- `POST /widget/api/runs/{run_id}/stop` checks that the caller owns the run, then sets `run:stop:{run_id}` with a TTL.
- The worker checks the flag between model chunks and tool events, and ends the run with `stopped`. A tool call already running finishes or times out first.
- A run that waits for approval has no worker. It ends as `stopped` at once, and its requests are cancelled.

## Reconnect

- `GET /widget/api/runs/{run_id}/events` with `Last-Event-ID` resumes from that entry.
- Reconnecting works while the stream is retained (`CHAT_STREAM_RETENTION_SECONDS`, default 600 s after the last event). After that, `GET /widget/api/runs/{run_id}` returns the stored status, answer, and error code.
- Ownership is checked on every reconnect.
