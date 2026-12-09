# P3-04: App tools and per-role policy

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Attach tools to an app with a policy per tool: allowed roles, approval (never, always, when arguments match a condition), timeout, and rate limit. A run only offers the model the tools the caller's roles may use. ([P3 step 4](../phases/P3.md#4-app-tools-and-per-role-policy)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; check the current Pydantic AI and MCP documentation before writing the full spec.

- `PUT /console/api/apps/{app_id}/tools/{tool_id}` with `{enabled, role_ids, approval: {mode, condition}, timeout_seconds, calls_per_minute}`.
- A role not in `role_ids` never sees the tool in the model's tool list; a call to it anyway (forged by the model) is refused with `tool_not_allowed` and audited.
- Approval condition: a JSON condition on arguments, for example `amount > 100` (operators `>`, `>=`, `<`, `<=`, `=`, `in`); invalid conditions are refused on save.
- Rate limit per tool per end user per minute, using the P2 limiter; refused calls return `tool_rate_limited` to the model.
- Readiness gains a check: a tool attached to the app but allowed to no role, or a tool whose credentials are missing.

## 3. Access and limits

- Owners and admins configure; end users act only through their role's policy. Limits follow the phase plan's suggested defaults, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None beyond the phase plan.
