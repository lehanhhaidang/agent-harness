# P3-07: Approval, idempotency, and audit

**Status:** approved by the owner (2026-12-09).

## 1. Goal

When a tool call needs approval (the policy from P3-06), pause the run, store its state, let the right person approve or reject, then resume exactly once ([P3 step 7](../phases/P3.md#7-approval-idempotency-and-audit)). Expire requests nobody decides, never run a tool call twice, and record every call and decision in an audit log that cannot be edited.

## 2. Behavior

Sources:
- **Pydantic AI, installed version** (read in its source):
  - A tool marked `requires_approval`, or one that raises `ApprovalRequired`, ends the run with a `DeferredToolRequests` output. It lists `approvals` as `ToolCallPart`s and `validated_args`, the exact arguments the tool will receive.
  - The run is resumed by a new run with the stored message history and `DeferredToolResults(approvals={call_id: ToolApproved() | ToolDenied(message)})`. A resumed call's arguments are validated again.
  - `answered_by` is not checked by Pydantic AI, so we authorize the decision ourselves.
  - Histories serialize with `ModelMessagesTypeAdapter`.
- **Other frameworks:**
  - [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/human_in_the_loop/) and [LangChain](https://docs.langchain.com/oss/python/langchain/human-in-the-loop) both end the paused run, return the pending calls with a resumable state, and continue in a new run after the decisions.
  - LangChain warns that decisions matched by position can approve the wrong call, so decisions are keyed by call id.
  - Copilot Studio's approval gate shows requests in the channel where the agent runs.
- **The reference platform's human input** (read in its source):
  - a form row per paused workflow with status, `expiration_time`, and who submitted it (an account or an end user). The suggested timeout is 36 hours;
  - a paused chat is resumed on the same conversation and the same message: the message is `paused`, then back to normal when the run continues (`resume` in its advanced chat generator).
- **Component 7** (decided):
  - the policy and approver come from P3-06;
  - the timeout and its outcome are admin settings, with reject as the suggested outcome;
  - approvers approve or reject only;
  - every call has an idempotency key, and an audit log records every call and decision.
- **Celery** ([docs](https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html)): on Redis, a task delayed longer than the visibility timeout is delivered again, so long waits use a periodic beat job, not delayed tasks.

### Pausing

1. **A call that needs approval**
   - *Input:* A staff user asks the bot to email a customer. `send_email` is in `approval` mode for staff, with the admin as approver.
   - *Result:*
     - The runtime stops at the deferred call. Calls in the same model response that need no approval run normally first, as Pydantic AI does.
     - In one transaction:
       - the serialized history and the deferred requests are stored in `run_states`, keyed by the run;
       - one `approval_requests` row is stored per pending call, with:
         - the run, message, and conversation;
         - the call id and tool;
         - the validated arguments and their SHA-256 hash;
         - the approver kind (`admin` or `end_user`) and the end user;
         - `status: pending` and `expires_at`;
       - the message becomes `waiting`, with the text so far.
     - The run then publishes `input_required` and its worker task ends. The run itself is not over: it continues later under the same run id and message, as the reference platform does. OpenAI Agents SDK and LangChain also end the paused execution and continue from its stored state in the same conversation.
   - **Stream contract** (`docs/CHAT_STREAMING.md`): `input_required` is a new event with `requests: [{request_id, tool, approver, expires_at}]`. It ends the stream for now but is not terminal: after the decisions, more events follow on the same run's stream, and the run still ends with exactly one terminal event (`message_end`, `error`, or `stopped`).
     - When the approver is the end user, each request also carries `arguments`, the validated arguments. The person confirming must see what they confirm. This is the one exception to P3-01's rule that tool arguments never reach the chat client (owner, 2026-12-09). Requests an admin approves never show arguments in the chat.
   - A waiting run does not count toward the deployment's active run limit.
   - **Message status:** `waiting` is a new status. Status still only moves forward, with one documented exception: `waiting → running` when the run resumes.

2. **The approver is told**
   - *Result:*
     - Admin approver: the request appears in the workspace's approval inbox (step 9), and the Admin UI shows a pending count. Email and other channels come later.
     - End user approver: the widget or page shows a confirmation card (step 8). Reopening the conversation shows it again, because `GET …/runs/{run_id}` returns the pending requests.

### Deciding

3. **An admin decides**
   - *Input:* `POST /console/api/approvals/{request_id}/decision` with `{decision: "approve" | "reject", reason?}` from an owner or admin of the workspace.
   - *Result:*
     - The row is locked. The first decision sets `approved` or `rejected`, with `decided_by` (the account), `decided_at`, and the reason.
     - `GET /console/api/approvals?status=pending` lists pending requests with the app, tool, arguments, the end user, the conversation's last messages, and the expiry.

4. **An end user decides**
   - *Input:* `POST /widget/api/runs/{run_id}/approvals/{request_id}` with `{decision}`, or the same under `/v1`.
   - *Result:*
     - Accepted only when the approver is `end_user` and the caller is the same verified end user who owns the run. Anyone else gets `403 not_approver`.
     - `decided_by` records the end user.

5. **Two decisions at once**
   - *Result:* Only the first one is applied. The second gets `409 already_decided`, with the status that won.

6. **Resuming**
   - *Result:*
     - When every request of a run is decided or expired, one resume task is queued. A database flag on the run makes queueing happen once.
     - The resume task claims the same run (`waiting → running`, a conditional write, so only one task resumes it) and continues the same message: the answer keeps its earlier text and appends the rest. No new run or message is created.
     - The run is resumed with `ToolApproved()` or `ToolDenied("The administrator did not approve this action.")`. A rejection's reason is included only when the admin wrote one.
     - Clients keep following the same run: `GET …/runs/{run_id}` shows `running` again, and its event stream continues after the `input_required` event (resume with `Last-Event-ID`).
     - Before running an approved call, the resume checks that the tool is still attached and enabled and the role's mode is not `blocked`. A call that is no longer allowed is denied with `tool_not_allowed`. Component 7 had deferred this check; the owner pulled it forward because it is cheap (2026-12-09).

### Timeouts

7. **Nobody decides in time**
   - *Result:*
     - A `beat` service (Celery beat, new in compose) runs `expire_approvals` every minute. Requests past `expires_at` get the admin-set outcome:
       - `rejected`, the suggested default;
       - or `approved`, only when the admin chose it for that tool.
     - `decided_by` is `system:timeout`, and the run resumes as in example 6.
   - Suggested timeouts, admin-configurable per tool attachment under an operator ceiling (owner, 2026-12-09):
     - admin approver: 24 hours;
     - end user approver: 30 minutes, since the person is in the chat.

8. **The user leaves or deletes the conversation**
   - *Result:* Deleting a conversation cancels its pending requests (`cancelled`) and their run states. A stop request on a waiting run does the same.

8b. **Approval inside an app called as a tool** (P3-04, item 11)
   - *Result:* A nested run (one with `parent_run_id`) whose tool call needs approval does not pause. The call is refused with `approval_not_supported_in_app_tool`, the nested run's model is told, and the calling run continues. Pausing nested runs is left for later.

### Executing once

9. **Idempotency key**
   - *Result:* Every tool call has the key `<run_id>:<call_id>`. A resumed run has the same run id, so its keys match the paused calls. The key is passed to tools that accept one: an `Idempotency-Key` header for OpenAPI and HTTP tools that declare it, and the `Message-ID` for `send_email`, which is derived from the key instead of being random as in P3-02.

10. **Never twice inside the harness** (owner, 2026-12-09)
    - *Result:*
      - Before a tool runs, a `tool_executions` row with the key is inserted as `started`; it is unique per key. It becomes `succeeded` or `failed`, with the result.
      - When a task is delivered again (worker crash, Redis redelivery) and the key already exists:
        - `succeeded` or `failed`: the stored result is reused and the tool is not called again;
        - `started`, so the earlier attempt died during the call: the tool is not called again. The model gets `tool_outcome_unknown` ("the action may or may not have happened; tell the user to check"). The admin sees it in the audit log.
    - This is at-most-once execution, which P3's acceptance requires: the email is sent once even if the resume runs twice. Component 7 had listed this as later hardening.

### Audit log

11. **What is recorded**
    - *Result:* An append-only `audit_events` table. One row per event:
      - tool calls: `tool_call.allowed`, `tool_call.refused` (with the code: `tool_not_allowed` or `tool_rate_limited`), `tool_call.succeeded`, `tool_call.failed`, and `tool_call.outcome_unknown`;
      - approvals: `approval.requested`, `approval.approved`, `approval.rejected`, `approval.expired`, and `approval.cancelled`;
      - admin tests from the Admin UI: `tool_call.tested` (P3-09);
      - configuration (owner, 2026-12-09): a tool attached or detached, a policy changed, an MCP tool approved.
    - Each row has:
      - the workspace, app, and run;
      - the actor: an account, an end user, `model`, or `system`;
      - the tool, the arguments, and their hash;
      - the result status and error code;
      - the time.
    - Results themselves are not copied there; they stay on the message.
    - Secrets never appear: tool settings and credentials are not arguments.

12. **Reading it**
    - *Input:* `GET /console/api/audit-events` with filters (app, tool, actor, action, time range), newest first, paged.
    - *Result:* Owners and admins read it. There is no API to change or delete rows, and the repository has no update or delete method for them.
    - Retention follows workspace deletion only in this step. A retention setting comes later.

### Implementation notes

- **What a resume uses.** The run continues with the prompt, provider, and model it began with, stored in `run_states`. The credentials and the tools' policy are read again. A changed prompt applies to the next question.
- **An approved call is bound to its arguments.** The resumed call must have the hash the approver saw; otherwise it is refused with `tool_not_allowed`. An approval counts for that one call, not for later calls that reuse its id.
- **Approved, but the tool cannot run** (a deleted credential, an unreachable MCP server): refused with `tool_unavailable` instead of `tool_not_allowed`, since no policy forbids it.
- **A worker that dies while resuming.** The resume holds a lock in Redis that outlives the longest run by a margin. The redelivered task tries again every 30 s until the lock expires, then continues from the stored pause. After three attempts the run fails. What was already streamed may be sent again; the stored answer holds it once.
- **At most once has one limit.** The key is the model's call id. If the worker dies after the model made a *new* call that needs no approval, the model is asked again and may make that call under another id. Calls that need approval wait again instead.
- **A lost queue message.** The minute job also queues again runs that were queued over 10 minutes ago and neither ended nor paused again.
- **A decision after `expires_at`** is too late even when the minute job has not run yet: the timeout outcome applies and the caller gets `409 already_decided` with `expired: true`.
- **Who may decide.** An admin cannot decide a request meant for the end user, and the inbox does not list it: `403 not_approver`. Another user's run answers `404 run_not_found`, like every other endpoint, so nobody learns that it exists.
- **Deleting a conversation** removes its requests. The `approval.cancelled` events stay in the audit log, which refers to apps and runs by id only.
- **Audit actions for configuration:** `config.tool_attached`, `config.tool_detached`, `config.tool_policy_changed` (names of the changed fields and the modes, never setting values), and `config.mcp_tools_approved`. Deleting an import or an MCP server also detaches its tools; that is not recorded yet.
- **The result status** is the action itself (`tool_call.succeeded`, `tool_call.failed`), so there is no separate column.
- **`tool_executions`** keeps each result so it can be reused, so a result is stored there and on the message until the conversation is deleted.
- **Operator settings:** `APPROVAL_ADMIN_TIMEOUT_SECONDS` (24 h), `APPROVAL_END_USER_TIMEOUT_SECONDS` (30 min), `APPROVAL_MAX_TIMEOUT_SECONDS` (7 days), and `APPROVAL_MAX_PENDING_PER_RUN` (10; more calls are refused with `too_many_approvals`).
- **The widget until step 8:** a paused answer keeps its text and frees the composer. It does not show yet that it waits, and the rest of the answer appears after reopening the conversation.

## 3. Access and limits

- Admin approvals: owners and admins of the workspace. End user approvals: only the verified end user who owns the run. Anonymous visitors cannot be end user approvers (P3-06).
- Suggested defaults, admin-configurable under operator ceilings:
  - timeouts of 24 hours (admin) and 30 minutes (end user);
  - outcome on timeout: reject;
  - at most 10 pending requests per run.
- The `beat` service runs once per deployment. Compose and the docs say so.

## 4. Not in this step

- Editing arguments before approving; "approve for the rest of the conversation".
- Email, webhook, and messaging channels for approvers (P4).
- Cumulative limits that stop a large action being split into small ones, and showing the approver the retrieved chunks and injection flags (component 7 hardening, P8).
- Audit retention settings. (CSV export moved into P3-09, owner 2026-12-10.)
- Chat UI (step 8) and Admin UI (step 9).

## 5. Open questions

- None (settled with the owner, 2026-12-09):
  - arguments shown to the end user when they are the approver;
  - timeouts of 24 hours for admins and 30 minutes for end users, rejecting on timeout;
  - re-checking policy on resume;
  - at-most-once execution;
  - configuration events in the audit log.
- To update when committed:
  - `docs/CHAT_STREAMING.md` (the `input_required` event, the waiting status, and a run's stream continuing after a resume);
  - component 7 (two hardening items moved into P3).
