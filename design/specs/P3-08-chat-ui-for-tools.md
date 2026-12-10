# P3-08: Chat UI for tools

**Status:** approved by the owner (2026-12-10).

## 1. Goal

Show tool activity and approval requests in every chat surface: the widget, the standalone chat page, and the console's own chat page ("My chats"). Let end users confirm a call when they are its approver (P3-06, P3-07), and let `/v1` API clients do the same ([P3 step 8](../phases/P3.md#8-chat-ui-for-tools)). Admin views of arguments and results belong to the approval inbox and audit log (step 9).

## 2. Behavior

Sources (read 2026-12-10):
- **Chat UI component libraries:**
  - [Nuxt UI ChatTool](https://ui.nuxt.com/docs/components/chat-tool), [AI Elements Tool](https://elements.ai-sdk.dev/components/tool), [Telerik Tool Call](https://www.telerik.com/design-system/docs/components/tool-call/), and [LangChain's frontend guide](https://docs.langchain.com/oss/javascript/langchain/frontend/tool-calling).
  - A tool call is one compact line with a status: running, done, awaiting approval, or failed.
  - Details collapse by default. Running and finished labels differ ("Searching…" and "Searched").
  - Errors show plainly. Parallel calls resolve independently.
- **Approval in chat UIs:**
  - [AI SDK tool approvals](https://ai-sdk.dev/docs/agents/tool-approvals), [TanStack AI](https://tanstack.com/ai/latest/docs/ui/recipes/tool-approval), and [MUI X Chat](https://mui.com/x/react-chat/ai-and-agents/tool-approval/).
  - The call is shown in an "approval requested" state with its input and Approve or Deny buttons.
  - The decision is keyed by the approval's own id, and the run continues afterwards.
- **Our stream contract** (`docs/CHAT_STREAMING.md`):
  - `tool_call_started` and `tool_call_finished` carry the tool name and status only;
  - P3-07 adds the `input_required` event, which pauses the stream and carries arguments only when the end user is the approver. After the decisions, the same run's stream continues;
  - clients ignore unknown events.

### Tool activity

1. **A line per tool call** (owner, 2026-12-10: shown unless the app turns it off)
   - *Input:* The stream has `tool_call_started {call_id, tool: "tavily_search"}`, and later `tool_call_finished {status: "succeeded"}`.
   - *Result:*
     - Inside the assistant's message, a compact line appears at the point where the call happened: a spinner and "Searching the web…", then "Searched the web" with a check mark.
     - A failed call shows "Could not search the web" without the error code; the code is for admins.
     - Several calls show one line each, and each updates on its own.
     - Lines are not expandable for end users, because arguments and results stay with admins (P3-01).
     - An app setting `show_tool_activity`, default on, hides the lines. The answer then shows only the usual typing indicator.

2. **What the line says**
   - *Result:*
     - Native tools ship running and finished labels in English and Vietnamese, for example `fetch_page` → "Reading a web page…" and "Read a web page".
     - Every other tool (MCP, OpenAPI, HTTP, app) shows its `display_label`, a field on the P3-06 attachment that the admin may set. Without one, it shows "Using a tool…" and "Used a tool". Never the raw tool name (owner, 2026-12-10), which can expose internal names such as `crm__create_ticket`.

3. **Reload and history**
   - *Result:* A stored message shows the same lines from its `tool_calls` (`{tool, status}`), in order, before its text. History needs no other change.

### Waiting for an admin

4. **The run waits**
   - *Input:* `input_required` arrives, with `approver: "admin"`.
   - *Result:*
     - The message keeps its text so far and shows "Waiting for approval" with the tool's label and the time it expires.
     - The composer stays usable, so the user may ask something else. The waiting message stays in place.

5. **Learning the decision** (owner, 2026-12-10: polling)
   - *Result:*
     - While the widget or page is open, it asks `GET …/runs/{run_id}` every 10 s, and once when it is opened again.
     - When the run is `running` again (P3-07, example 6), the client reopens the same run's stream after the `input_required` event (`Last-Event-ID`). The answer continues in the same message.
     - A rejection or expiry shows "Not approved" or "Approval expired" on the line, and the model's reply follows, since the model is told the outcome.
   - Pushing decisions over a long-lived connection is left out: a request may wait up to 24 hours, and a widget is rarely open that long.

### End user confirmation

6. **The confirmation card**
   - *Input:* `input_required` with `approver: "end_user"` and `arguments`.
   - *Result:* The message shows a card with:
     - the tool's label;
     - the arguments as a list of labels and values, using the descriptions from the tool's schema and each argument's own name when there is none;
     - long values cut at 300 characters with "Show more";
     - nested objects shown as indented lists, never raw JSON;
     - the time left before it expires;
     - **Confirm** and **Cancel** buttons.
   - Several requests in one turn show one card each. The run continues when all are decided.

7. **Deciding**
   - *Input:* The user presses Confirm.
   - *Result:*
     - The client posts `{decision: "approve"}` to `/widget/api/runs/{run_id}/approvals/{request_id}` (P3-07).
     - The buttons are disabled while it is sent, so a double click cannot send twice. The server answers `409 already_decided` to a repeat anyway.
     - The card becomes a line: "Confirmed: Send email". The client then follows the same run again, as in example 5.
     - Cancel sends `reject`, and the line reads "Cancelled".
   - *Errors:*
     - `409 already_decided`: the card shows the outcome that won, for example "Expired".
     - `403 not_approver`: "This request is not yours to confirm". This happens when the conversation is opened by another identity.
     - A network failure keeps the card and shows a retry message.

8. **Accessibility**
   - *Result:*
     - The card is a labelled group, and the buttons are reachable by keyboard.
     - The time left is announced only when the card appears, not every second.
     - Status changes are announced by the existing polite live region.

### `/v1` API

9. **Blocking mode**
   - *Input:* `POST /v1/chat/messages` with `response_mode: "blocking"`, and the run pauses.
   - *Result:* The response has `status: "waiting"` and `input_required: [{request_id, tool, approver, expires_at, arguments?}]`. `arguments` is present only for end user approval.

10. **Sending a decision**
    - *Input:* `POST /v1/runs/{run_id}/approvals/{request_id}` with `{decision}`, using the same API key and end user as the run.
    - *Result:* It is the same as the widget call (P3-07). The run keeps its id. In blocking mode, `GET /v1/runs/{run_id}` waits up to the blocking timeout and returns the final answer.

11. **Waiting for an admin through the API**
    - *Result:* `GET /v1/runs/{run_id}` returns `status: "waiting"` until a decision, then `running` and finally the answer, all under the same run id. Webhooks to tell API clients come later.

### Texts

12. **Languages**
    - *Result:* Every new text is in the English and Vietnamese locale files: line states, card buttons, errors, and the native tool labels.
    - A widget shows the end user's language, as it does today.
    - Labels the admin sets (`display_label`) are shown as written.

### Implementation notes

- **Where labels come from.** `tool_call_started`, `tool_call_finished`, `input_required`, and stored `tool_calls` carry `label`, the attachment's `display_label` when the call was made. The raw `tool` name stays in the API for `/v1` clients; the chat never shows it.
- **Refused calls in history.** Stored `tool_calls` gain `refusal` (`rejected` or `expired`), so a reloaded answer still says "Not approved" or "Approval expired".
- **Place of the lines after a reload.** Each stored call also keeps its `position` in the answer, so the lines return to where the calls happened instead of standing before the text.
- **Argument labels.** `input_required` carries `descriptions`, by dotted path, next to `arguments`. Both are stored with the request, so a later change of the tool does not change what was shown.
- **`show_tool_activity`** is enforced by the server: when it is off, tool events are not sent and `tool_calls` is empty. Approval requests are always sent.
- **Blocking reads.** `GET /v1/runs/{run_id}?response_mode=blocking` waits for a run in progress. It answers at once while the run still waits for a decision.
- **After a reload** the client does not know the id of the `input_required` event, so it reads the run's stored state every 2 s once the run goes on, instead of its stream. The answer then appears in larger pieces.
- **A question asked meanwhile** does not disturb the waiting answer: each event belongs to the answer of its own run.

## 3. Access and limits

- End users see only their own conversations' lines and cards, as today. The card's arguments are those P3-07 sends, only for end user approval.
- Only the run's own end user can decide (P3-07). The console's "My chats" works the same for the signed-in member.
- Polling every 10 s happens only while a request is waiting and the page is visible. It stops after 30 minutes without a decision; the user can reopen to check again.

## 4. Not in this step

- Showing arguments or results of calls to end users, apart from confirmation cards.
- Push updates (server-sent events or webhooks) for decisions.
- Editing arguments on the card.
- Admin views: the approval inbox and the audit log (step 9).

## 5. Open questions

- None (settled with the owner, 2026-12-10):
  - tool activity lines are shown unless the app turns them off;
  - names come from labels the admin sets, never raw tool names;
  - polling every 10 s, for up to 30 minutes.
- This step adds two settings to P3-06's attachment and app:
  - `display_label` on each attached tool;
  - `show_tool_activity` on the app.
