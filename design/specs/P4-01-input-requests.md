# P4-01: Input requests

**Status:** approved by the owner (2026-12-15).

## 1. Goal

Generalize P3's approval into one **input request**: a run pauses and asks a person to confirm, choose, or fill a form, then continues with the answer ([P4 step 1](../phases/P4.md#1-input-requests)). Harness tools and the model (through a new `ask_user` tool) can raise one. A form may contain **secret** fields (API keys, passwords) whose values never pass through the model, the stored history, or the logs.

Settled with the owner (2026-12-15):

1. **Who asks:** harness code (P3 approvals and harness tools, such as the Setup Agent in P4-03) and the model through `ask_user`. MCP servers asking through elicitation come later.
2. **Secrets:** only harness tools may ask for secret fields. They are entered in a separate dialog that posts straight to the API, never as a chat message, following MCP's URL mode. Forms written by the model or an MCP server cannot contain secret fields.
3. **Field types:** MCP's form subset (string with formats and lengths, number and integer with bounds, boolean, single and multiple choice), plus `secret`. No file fields yet.
4. **Storage:** approval requests become input requests in one table with a `kind`. The P3 approval endpoints stay as they are, so the current widget and Admin UI keep working.

## 2. Behavior

Sources:
- **MCP elicitation** ([spec, latest](https://modelcontextprotocol.io/specification/latest/client/elicitation); SDK `mcp` 1.30 types, read in its source):
  - form mode sends a `message` and a `requestedSchema`: a flat JSON Schema object whose properties are primitives only: `string` (`minLength`, `maxLength`, `format`: `email`, `uri`, `date`, `date-time`), `number` and `integer` (`minimum`, `maximum`), `boolean`, and enums (single choice, or an array of strings for multiple choice), each with `title`, `description`, and `default`;
  - the answer is `{action: "accept" | "decline" | "cancel", content}`: accept with the values, decline when the user says no, cancel when they dismiss it without choosing;
  - servers **must not** ask for passwords, API keys, access tokens, or payment details in form mode. Those go through URL mode: the user is sent to a page outside the client, so the value never passes through it ([SEP-1036](https://modelcontextprotocol.io/seps/1036-url-mode-elicitation-for-secure-out-of-band-intera)).
- **Pydantic AI 2.78** (read in its source): a tool may raise `CallDeferred(metadata, kind="question")` when it asks the user for content, or `ApprovalRequired(metadata)`. Both end the run with `DeferredToolRequests`, which carries each call's `metadata`. A question's answer is given back as the call's result on resume; an approved call runs the tool again.
- **The reference platform's human input** (read in its source): a form is a text body, input fields (paragraph, select, file, file list), and action buttons with an id and a title; the suggested timeout is 36 hours. There is no secret field type: credentials are entered only on settings pages.
- **Copilot Studio** ([sensitive data](https://learn.microsoft.com/en-us/microsoft-copilot-studio/voice-sensitive-data)): a question's variable can be marked sensitive, so its value is kept out of transcripts and logs.
- **P3-07** (approved): pause, store, decide, resume exactly once, timeouts, and the audit log. All of it applies to every kind of input request unless an example below says otherwise.

### Kinds

| Kind | Raised by | The person sees | Answer |
|---|---|---|---|
| `approval` | the tool policy (P3-06), unchanged | the tool and, for end users, its arguments | approve or reject |
| `confirm` | a harness tool or `ask_user` | a message and Yes / No | accept or decline |
| `choose` | a harness tool or `ask_user` | a message and 2 to 10 options; `multiple: true` allows several | accept with the chosen option ids, or decline |
| `form` | a harness tool or `ask_user` | a message and up to 10 fields | accept with the values, or decline |

Every kind except `approval` can also be dismissed (`cancel`).

### Asking

1. **The model asks the user to choose**
   - *Input:* The app has `ask_user` attached and allowed for the caller's role. The user writes "send the report to my team"; the model calls `ask_user` with `{kind: "choose", message: "Which team?", options: [{id: "sales", label: "Sales"}, {id: "hr", label: "HR"}]}`.
   - *Result:*
     - The arguments are validated (example 9). The run pauses as in P3-07: the message becomes `waiting` with its text so far, one `input_requests` row is stored with `kind: choose`, `asker: model`, and the request, and `input_required` is published.
     - The event's request carries `request_id`, `kind`, `message`, `options`, `expires_at`, and `approver: end_user`. The widget shows the options as buttons under the answer.

2. **A harness tool asks for a form**
   - *Input:* A harness tool (in P4-03, the Setup Agent's "add provider" tool) needs a provider and a key. It raises an input request with `kind: form` and the schema `{provider: {type: "string", enum: [...], title: "Provider"}, api_key: {type: "string", format: "secret", title: "API key", handler: "provider_credential"}}`.
   - *Result:*
     - The run pauses as in example 1, with `asker: tool` and the tool's name.
     - The event's request carries the schema in `form`, without handler names. A field with `format: "secret"` carries no value and no default.
     - The widget renders the non-secret fields in the chat card and a **Enter API key** button for the secret field. The button opens a dialog of the harness (in the widget and the Admin UI, a modal over the chat); its input is masked and is never added to the chat.

### Answering

3. **The user answers a question**
   - *Input:* `POST /widget/api/runs/{run_id}/inputs/{request_id}` (or the same under `/v1`) with `{action: "accept", content: {choice: ["sales"]}}`.
   - *Result:*
     - Only the end user who owns the run may answer, as for P3 end-user approvals; anyone else gets `404 run_not_found` or `403 not_approver`.
     - The content is validated against the stored request (example 10). The row is locked, and the first answer wins; a second gets `409 already_decided` with the status that won.
     - The row becomes `answered` with the content, `decided_by: end_user:<id>`, and `decided_at`. The run resumes as in P3-07 example 6, on the same run and message.
     - The model receives the answer as the result of its `ask_user` call: `{"action": "accept", "content": {"choice": ["sales"]}}`.

4. **The user declines or dismisses**
   - *Input:* the same endpoint with `{action: "decline"}` or `{action: "cancel"}`.
   - *Result:* the row becomes `declined` or `cancelled`. The model receives `{"action": "decline"}` or `{"action": "cancel"}` and continues; a harness tool is told the same and decides what to do (usually it stops and says so).

5. **A form with a secret field is answered**
   - *Input:* the same endpoint with `{action: "accept", content: {provider: "openai", api_key: "sk-..."}}`, sent by the dialog over HTTPS.
   - *Result:*
     - Before anything is stored, the API calls the field's **secret handler** with the value, as the caller who answers. A handler is a use case registered by name in the harness (for example `provider_credential`, which saves an encrypted provider key exactly as the Admin UI does). It returns an outcome: `stored` or an error code. Tools cannot name a handler that is not registered, and the model cannot name one at all.
     - When the handler fails (for example `invalid_credential`), the answer is refused with `422 invalid_input` naming the field and the code, and the request stays pending so the user can try again.
     - When it succeeds, the stored content and everything after it hold `"provided"` in place of the value: the `input_requests` row, the run's history, the tool's arguments and result, stream events, the audit log, and the message.
     - The tool runs again with `{provider: "openai", api_key: "provided"}` and reads what it needs from where the handler stored it.
     - The value is never logged: the endpoint's validation errors name fields but never echo input, and request bodies of this endpoint are excluded from any request logging.

6. **An admin approval, as in P3**
   - *Result:* unchanged. `POST /console/api/approvals/{request_id}/decision`, `POST …/runs/{run_id}/approvals/{request_id}`, the approval inbox, and the `approval` statuses (`approved`, `rejected`) keep working. The new endpoint also accepts `approval` requests, with `accept` meaning approve and `decline` meaning reject.

### Timeouts and ends

7. **Nobody answers**
   - *Result:* the minute job of P3-07 expires the request. `confirm`, `choose`, and `form` requests become `cancelled` with `decided_by: system:timeout`, and the model or tool receives `{"action": "cancel", "reason": "timeout"}`. The suggested timeout is the end-user approval timeout of P3-07 (30 minutes), admin-configurable per tool attachment.

8. **Stop, delete, nested runs**
   - *Result:* as in P3-07: stopping the run or deleting the conversation cancels its pending requests; a nested run (an app called as a tool) cannot pause, so `ask_user` there fails with `approval_not_supported_in_app_tool` and the calling run continues.

### Validation

9. **What the model may ask** (`ask_user` arguments)
   - `message`: 1 to 1,000 characters.
   - `choose`: 2 to 10 options with unique ids (1 to 64 characters) and labels (1 to 100 characters).
   - `form`: 1 to 10 fields in MCP's subset. Field names are 1 to 64 characters of letters, digits, and `_`. `format: "secret"` or any `handler` is refused.
   - Invalid arguments fail the call with `invalid_input_request` and a short reason the model can fix; nothing is paused.

10. **What the user may answer**
    - Values are checked against the stored schema: types, `required`, lengths, bounds, formats, and option ids. A failure is `422 invalid_input` with the field name and the rule, never the value.
    - `content` is only accepted with `accept`.

### Stream, history, and audit

11. **Event and run state**
    - `input_required` keeps its fields and adds `kind`, `message`, and, depending on the kind, `options`, `multiple`, or `form` (the schema). `GET …/runs/{run_id}` lists open requests the same way.
    - Conversation history shows each answered question with its message and the answer the user gave (secret fields as `"provided"`), so a reloaded chat shows what was chosen.

12. **Audit log**
    - New actions: `input.requested`, `input.answered`, `input.declined`, `input.cancelled`, and `input.expired`, with the kind, the asker, and the field names. Answers are not copied there; they stay on the request. Approvals keep their `approval.*` actions.

### Implementation notes

- **Mapping onto Pydantic AI.** One mechanism for every asker: a tool declares `asks(call)`, checked before the call runs, and the runner raises `ApprovalRequired` when it returns a question. On resume the call is approved and runs again with the answer in `ToolCall.answer`, read from the stored request by call id. `ask_user` then returns the answer as its result. The answer is never passed through the call's arguments, which the model sees. (The draft proposed `CallDeferred(kind="question")` for `ask_user`; one path for both askers proved simpler, and the behavior is the same.)
- **A call in `approval` mode that also asks** (`ask_user` set to approval for a role) is approved first, then asks its question in a second pause of the same run.
- **The event field is `form`**, not `schema`, which would shadow a method of the response model.
- **Validation errors never echo input.** FastAPI's `422` for a malformed body leaves out each error's `input` on every endpoint, so a secret in a body that fails to parse is not sent back.
- **A secret handler that succeeded stays done** when the answer then loses a race to another answer (`409`); handlers must be safe to run again with the same value.
- **One table.** `approval_requests` is renamed `input_requests` and gains `kind`, `asker` (`policy`, `tool`, or `model`), `message`, `request` (options or schema, JSON), `answer` (JSON), and the statuses `answered` and `declined`. Existing rows become `kind: approval`. Repositories and services keep their approval names where the behavior is approval-only.

## 3. Access and limits

- `ask_user` is a native tool: admins attach it to an app and set its mode per role like any tool (P3-06). It is not attached by default.
- Questions are answered only by the end user who owns the run. Admin approvals stay as in P3-07.
- Forms with secret fields are answered only by a signed-in end user or account, never an anonymous visitor.
- Suggested defaults, admin-configurable under operator ceilings: timeout 30 minutes; at most 10 open requests per run (shared with approvals); limits of example 9.

## 4. Not in this step

- MCP elicitation: MCP servers asking the user through the harness.
- File fields.
- Answering in messaging channels and a standalone page for secret fields reached from a channel (P4-06).
- The Setup Agent's tools and its secret handler for provider keys (P4-02 and P4-03). This step ships the handler registry and a test handler.
- Editing an answer after it was sent.

## 5. Open questions

- None (settled with the owner, 2026-12-15):
  - anonymous visitors may answer questions without secret fields;
  - `ask_user` is not attached to new apps by default.
