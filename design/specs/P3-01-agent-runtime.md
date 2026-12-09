# P3-01: Agent runtime

**Status:** draft, waiting for the owner's approval.

## 1. Goal

Run every chat turn through a Pydantic AI agent loop that can call tools, behind our own ports, so later steps can add tools without touching callers ([P3 step 1](../phases/P3.md#1-agent-runtime)). With no tools, which is every app until step 6, the answer, stream events, stored message, usage, and errors stay exactly as they are today.

## 2. Behavior

Sources:
- **Pydantic AI, installed version** (read in its source):
  - `Agent.run_stream_events()` streams every event of a run: text parts and deltas, `FunctionToolCallEvent`, and `FunctionToolResultEvent`, then the final result. It also accepts `deferred_tool_results`, which step 7 uses to resume.
  - `Agent.run_stream()`, used today, stops at the first output and does not execute tool calls made after it, so it cannot run an agent loop.
  - `UsageLimits` has `request_limit` and `tool_calls_limit`; going over either raises `UsageLimitExceeded`.
  - Tools can be built from a JSON schema (`Tool.from_schema`), so tools stay defined by our own registry.
- **Component 4:** the runtime stays behind our ports; application code does not depend on Pydantic AI.
- **Chat streaming contract** (`docs/CHAT_STREAMING.md`): clients ignore unknown event types, and every run has exactly one terminal event.
- **Our choices:**
  - Tool events carry the tool's name and status, never its arguments or results. Those may hold data the end user should not see verbatim, so they are stored on the message for admins.
  - History sent to the model stays as question and answer text; earlier turns' tool calls are not replayed.

### Normal path

1. **A chat turn without tools behaves as today**
   - *Input:* Any existing chat turn. The app has no tools; step 6 adds them.
   - *Result:*
     - The same events in the same order: `run_started`, then `retrieval` when the app has knowledge, then `text_delta`… and `message_end`.
     - The same stored message: text, status, usage, latency, provider, model, prompt version, and sources.
     - Every existing chat, widget, `/v1`, and console test passes unchanged.

2. **The runner port**
   - *Result:*
     - `ChatModelRunner.stream(request, on_delta)` becomes `ChatModelRunner.run(request, sink)`.
     - `ModelRequest` gains `tools`: a sequence of `RunTool` records, each with `name`, `description`, `parameters` (JSON schema), and an `invoke` callable returning a `ToolOutcome` (`ok` text or an `error` code). These types are ours. The Pydantic AI adapter turns them into agent tools.
     - `sink` receives our own run events (`TextChunk`, `ToolCallStarted`, `ToolCallFinished`) and returns `False` to stop.
     - `ModelResult` gains `tool_calls`: one record per call with `call_id`, `tool`, `arguments`, `status`, `result` (cut to the result size limit), `error_code`, and `latency_ms`. Its usage is the sum over all model requests in the run.

3. **A chat turn that calls a tool** (tested with a fake tool, since no app has tools yet)
   - *Input:* A request with a tool `lookup_order(order_id)`. The model calls it once, then answers.
   - *Result:*
     - Events in this order:
       1. `run_started` and `retrieval`;
       2. any `text_delta`s the model wrote before the call;
       3. `tool_call_started {call_id, tool: "lookup_order"}`;
       4. `tool_call_finished {call_id, tool, status: "succeeded"}`;
       5. the answer's `text_delta`s;
       6. `message_end`.
     - The stored message text is every text delta sent, in order. The message stores its tool calls (a `tool_calls` JSON column on `messages`, like `sources`) with arguments and the cut result.
     - `message_end.usage` covers both model requests.
     - The tool result reaches the model wrapped in the same spotlighting boundary as retrieved knowledge (`<tool_result tool="…">…</tool_result>`). Matching tags inside the result are neutralized, as for documents.

4. **Stream contract update**
   - *Result:* `docs/CHAT_STREAMING.md` lists `tool_call_started` (`call_id` and `tool`) and `tool_call_finished` (`call_id`, `tool`, `status` `succeeded` or `failed`, and `error_code` when it failed). Neither is terminal.
   - `GET …/runs/{run_id}` and history reload return a message's tool calls as `{tool, status}` only.

### Edge cases and errors

5. **A tool fails**
   - *Input:* The tool returns `ToolOutcome.error("order_not_found")` or raises.
   - *Result:*
     - `tool_call_finished` has `status: "failed"` and the `error_code`. A raised exception is logged and reported as `tool_error`.
     - The model receives a short error text and continues. The run itself does not fail.

6. **Too many tool calls**
   - *Input:* The model keeps calling tools past `CHAT_MAX_TOOL_CALLS_PER_RUN` (operator setting, default 10; P3 step 6 adds per-app values).
   - *Result:* The run ends with `error {code: "tool_limit_reached", status: 422}`. The message keeps the text and the tool calls so far, with status `failed`.

7. **Stop during a tool call**
   - *Input:* A stop request arrives while a tool runs.
   - *Result:* The flag is checked between events, as today. The tool in progress finishes (or hits its timeout), no further model request is made, and the run ends with `stopped`.

8. **Run timeout**
   - *Result:*
     - The whole run, including tool calls, is limited by `CHAT_RUN_TIMEOUT_SECONDS` (operator setting, default 300). Today's model timeout is a fixed 120 s; 300 leaves room for a few tool calls.
     - A single tool call is limited by `CHAT_TOOL_TIMEOUT_SECONDS` (default 30). When it runs out, the call becomes `failed` with `tool_timeout` and the model continues.

9. **Provider errors**
   - *Result:* The same mapping as today (`model_unavailable`, `model_quota_exceeded`, …) through `classify_model_error`, whether the error happens before or after a tool call.

## 3. Access and limits

- No new caller or permission. Which tools a run may get is decided in step 6. In this step the toolset is always empty outside tests.
- Operator settings: `CHAT_MAX_TOOL_CALLS_PER_RUN` (10), `CHAT_RUN_TIMEOUT_SECONDS` (300), `CHAT_TOOL_TIMEOUT_SECONDS` (30), and `TOOL_RESULT_MAX_CHARS` (20,000).

## 4. Not in this step

- The Tool Registry and native tools (step 2), MCP (step 3), custom tools (step 4), the code sandbox (step 5), attaching tools to apps (step 6), approvals and `input_required` (step 7), and showing tools in the chat UI (step 8).
- Replaying earlier turns' tool calls in history.

## 5. Open questions

- None. The owner should confirm two changes to today's behavior:
  - the run timeout grows from a fixed 120 s to an operator setting with a default of 300 s;
  - tool events never carry arguments or results to the chat client.
