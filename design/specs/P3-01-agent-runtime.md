# P3-01: Agent runtime

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Run every chat turn through a Pydantic AI agent with toolsets, behind the existing `ChatModelRunner` port, so tools can be added without changing callers. Without tools the answer, stream events, usage, and errors are exactly as today. ([P3 step 1](../phases/P3.md#1-agent-runtime)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; check the current Pydantic AI and MCP documentation before writing the full spec.

- Chat turn with no tools: same `text_delta`, `retrieval`, `message_end` events and stored message as before (existing tests are the examples).
- Chat turn with a tool: events `tool_call_started {call_id, tool, arguments}` and `tool_call_finished {call_id, status, summary}` appear between deltas; the stored message records each call.
- Tool-call budget reached (`max_tool_calls_per_run`, suggested 10): the agent stops calling tools and answers with what it has; event `tool_limit_reached`.
- A run paused for input: event `input_required {request_id, kind, …}`, run status `waiting`; resuming continues the same message (detailed in step 5).
- Update `docs/CHAT_STREAMING.md` with the new events; old clients ignore unknown events.

## 3. Access and limits

- Owners and admins configure; end users act only through their role's policy. Limits follow the phase plan's suggested defaults, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- Does `waiting` need its own message status, or is it a run state only? (proposed: a message status `waiting`, shown on history reload).
