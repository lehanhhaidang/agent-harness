# P3-08: Chat UI for tools

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Show tool activity and input requests in every chat surface, and let end users confirm when a tool's approver is the end user. ([P3 step 8](../phases/P3.md#8-chat-ui-for-tools)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; check the current Pydantic AI and MCP documentation before writing the full spec.

- Widget, standalone page, console: a compact line per tool call (tool label, status), expandable to arguments and result summary for admins only in the console.
- End-user confirmation card: the tool's label, a plain description of the action and its arguments, **Confirm** and **Cancel**; the decision posts to the chat API.
- Waiting for an admin: the message shows 'Waiting for approval' and updates when decided; reloading history shows the pending state.
- `/v1`: blocking mode returns `status: waiting` with `input_required`; `POST /v1/runs/{run_id}/inputs/{request_id}` sends a decision when the approver is the end user.
- All labels in English and Vietnamese.

## 3. Access and limits

- Owners and admins configure; end users act only through their role's policy. Limits follow the phase plan's suggested defaults, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None beyond the phase plan.
