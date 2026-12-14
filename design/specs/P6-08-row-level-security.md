# P6-08: Row-level security

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Add PostgreSQL row-level security on workspace tables as a second guard: off on a single-workspace install, on automatically once a second workspace exists. ([P6 step 8](../phases/P6.md#8-row-level-security)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis.

- Policies `workspace_id = current_setting('harness.workspace_id')` on workspace tables.
- Each session sets the workspace at the start of a request or task; operator and migration sessions bypass with a dedicated role.
- With RLS on, a query missing its workspace filter returns no rows (test).

## 3. Access and limits

- Operator setting.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None (settled 2026-12-09).
