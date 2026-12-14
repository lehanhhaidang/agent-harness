# P4-04: Triggers and background runs

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Run an app without a chat window from a schedule or a webhook, as a chosen role, with a run history that shows status, retries, and approvals. ([P4 step 4](../phases/P4.md#4-triggers-and-background-runs)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; check the current external documentation named there before writing the full spec.

- Schedule trigger: cron expression, time zone, role, input template; `next_run_at` indexed; beat queues due runs every minute; missed runs: an admin option per schedule, run once (default) or skip.
- Webhook trigger: a unique URL and a secret (header `X-Harness-Signature`, HMAC of the body); the JSON body fills the input template; bad signature `401`, disabled trigger `404`.
- A background run is a chat run without a chat window: its own end user per trigger (`trigger:<id>`), stored messages, tool calls, and approvals (admin inbox).
- Statuses `queued`, `running`, `waiting`, `succeeded`, `failed`; retries for model and tool failures with backoff; the history lists runs per trigger.
- Limits: 20 triggers per app, at most every 5 minutes, 30 webhook calls per trigger per minute (suggested, two-tier).

## 3. Access and limits

- Owners and admins configure; end users act only through their role's policy. Limits follow the phase plan's suggested defaults, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- Input template syntax: reuse prompt variables (`{{input.field}}`) (proposed).
