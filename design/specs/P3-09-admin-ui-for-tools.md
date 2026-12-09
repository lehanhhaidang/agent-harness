# P3-09: Admin UI for tools

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Give admins pages for tools: native tool credentials, MCP servers and tool approval, the app's Tools section with per-tool policy, the approval inbox, and the audit log. ([P3 step 9](../phases/P3.md#9-admin-ui-for-tools)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; check the current Pydantic AI and MCP documentation before writing the full spec.

- Workspace menu **Tools**: native tools (credentials), MCP servers (add, refresh, approve tools, see changed tools side by side).
- App menu **Tools**: attach tools, per tool the roles, approval mode and condition, timeout, rate limit; readiness links here.
- Workspace **Approvals** inbox: pending requests with app, role, end user id, tool, arguments, waiting time; **Approve** / **Reject** with an optional note; badge count in the sidebar.
- **Audit log**: filter by app, tool, status, date; export as CSV.
- Guide pages updated for tools and approvals.

## 3. Access and limits

- Owners and admins configure; end users act only through their role's policy. Limits follow the phase plan's suggested defaults, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None beyond the phase plan.
