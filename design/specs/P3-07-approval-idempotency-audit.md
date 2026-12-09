# P3-07: Approval, idempotency, and audit

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Pause a run when a tool call needs approval, store its state, let the right person approve or reject, resume exactly once, expire undecided requests, and audit everything. ([P3 step 7](../phases/P3.md#7-approval-idempotency-and-audit)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; check the current Pydantic AI and MCP documentation before writing the full spec.

- A call needing approval: the run stores the serialized message history and the deferred tool request, creates `approval_requests` row `{run, tool, arguments, approver: admin|end_user, expires_at}`, and streams `input_required`.
- Approve: status `approved`, a Celery task resumes the run with `ToolApproved`; the tool runs with idempotency key `run_id:call_id`; the answer continues in the same message.
- Reject: resumes with `ToolDenied(reason)`; the model is told the action was not approved.
- Timeout: a beat job every minute expires requests past `expires_at` with the admin-set outcome (default reject) and resumes the run.
- Two decisions at once: only the first wins (row lock); the second gets `409 already_decided`.
- Worker dies while resuming: the task is redelivered; the idempotency key keeps the tool from running twice; the resume is safe to repeat.
- Audit log rows for every tool call (allowed, refused, failed), approval request, decision (who, when), and result status; readable by owners and admins, never editable.

## 3. Access and limits

- Owners and admins configure; end users act only through their role's policy. Limits follow the phase plan's suggested defaults, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- Add a Celery beat service to compose for expiries (proposed), or expire lazily when someone looks?
