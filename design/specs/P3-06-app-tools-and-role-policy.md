# P3-06: App tools and per-role policy

**Status:** approved by the owner (2026-12-09).

## 1. Goal

Attach tools from the Tool Registry to an app and give each tool a policy per role ([P3 step 6](../phases/P3.md#6-app-tools-and-per-role-policy)). A run offers the model only the tools the caller's role may use, and marks the calls that need approval. Pausing and deciding those calls is step 7.

## 2. Behavior

Sources (read 2026-12-09):
- **Claude for organizations** ([manage tool access](https://support.claude.com/en/articles/13730515-manage-claude-s-tool-access)):
  - each connector tool, or a category such as read-only or write, is set to **Always allow**, **Needs approval**, or **Blocked**;
  - roles can be stricter, and the stricter of the role's and the admin's setting applies;
  - a new role starts at Needs approval.
- **OpenAI Agents SDK** ([human in the loop](https://openai.github.io/openai-agents-python/human_in_the_loop/)): `needs_approval` is `True` or a function of the call's arguments. When the arguments cannot be read safely, the call needs approval ("fail closed").
- **LangChain** ([human in the loop](https://docs.langchain.com/oss/python/langchain/human-in-the-loop)): approval is set per tool, and a tool can be left out of review entirely.
- **Microsoft Copilot Studio** ([add tools](https://learn.microsoft.com/en-us/microsoft-copilot-studio/add-tools-custom-agent)): a per-tool setting "Ask the end user before running", off by default and recommended for sensitive actions. Its newer approval gate is per tool and per agent.
- **Component 5** (decided): the admin sets which tools each role may call. Anonymous users are a role like any other, with a suggested default of no tools.
- **Our data model:** roles belong to an app (`app_roles`). P2's rate limiter counts messages per end user, per deployment, and per API key.

### Attaching tools

1. **Attach a tool to an app**
   - *Input:* `POST /console/api/apps/{app_id}/tools` with `{tool: "fetch_page"}`. The tool may be native (`fetch_page`), MCP (`crm__create_ticket`), OpenAPI (`shop__getOrder`), HTTP (`http__weather`), or an app (`app__hr`).
   - *Result:*
     - A row in `app_tool_attachments` stores the tool name (the table `app_tools` already holds apps offered as tools, P3-04), `enabled: true`, an optional `display_label` for the chat (P3-08), the tool's per-app `settings` (P3-02's admin-set values, with secret fields encrypted), `timeout_seconds`, and `calls_per_minute`.
     - Each role of the app gets a suggested mode, which the admin can change before saving (example 3).
   - *Errors:*
     - the tool does not exist or is not approved (an MCP tool still `pending` or `changed`) → `422 tool_not_available`;
     - already attached → `409 tool_already_attached`;
     - over the limit → `422 app_tool_limit`.

2. **Settings and limits per attachment**
   - *Input:* `PATCH /console/api/apps/{app_id}/tools/{tool}` with any of:
     - `enabled`;
     - `settings`;
     - `timeout_seconds`;
     - `calls_per_minute`;
     - `modes`;
     - `approver`.
   - *Result:*
     - Settings are validated against the tool's `settings_schema`.
     - The timeout is at most the operator ceiling (suggested 30 s, from P3-01). An app called as a tool is the exception: it runs a whole chat run, so its timeout defaults to and is capped by the run timeout (`CHAT_RUN_TIMEOUT_SECONDS`, 300 s), as the reference platform bounds a workflow called as a tool only by the whole workflow's time limit.
     - Detaching (`DELETE`) removes the row and its modes. Running conversations are not affected until their next turn.

### Policy per role

3. **Three modes per role** (owner, 2026-12-09, as Claude for organizations does)
   - *Input:* `modes: {"<role_id>": "allow" | "approval" | "blocked"}`, plus an optional approval condition (example 4).
   - *Result:*
     - `allow`: the tool is offered and runs at once.
     - `approval`: the tool is offered, and every call waits for a decision (step 7).
     - `blocked`: the tool is never offered to that role.
   - A role with no saved mode is `blocked`, so a newly created role gets no tools until an admin chooses.

4. **Approval only when arguments match** (owner, 2026-12-09)
   - *Input:* A role in `approval` mode with a condition, for example:
     ```json
     {"match": "any", "rules": [{"argument": "amount", "operator": ">", "value": 100},
                                 {"argument": "to", "operator": "not_ends_with", "value": "@example.com"}]}
     ```
   - *Result:*
     - When the condition is true, the call waits for approval. When it is false, the call runs at once.
     - Operators:
       - `=`, `!=`, `>`, `>=`, `<`, `<=`;
       - `in`, `not_in`;
       - `contains`, `not_contains`;
       - `starts_with`, `ends_with`, `not_ends_with`;
       - `is_empty`, `is_not_empty`.
     - `match` is `all` or `any`. `argument` is a top-level argument name or a dotted path, such as `body.amount`.
     - The condition is a structured form, not an expression string, so nothing is evaluated as code.
     - **Fail closed:** a missing argument, a type that does not fit the operator, or arguments that cannot be parsed all make the call wait for approval, as the OpenAI Agents SDK does.
   - *Errors:* a rule that names an argument not in the tool's schema, or an operator that does not fit its type → `422 invalid_condition` on save.

5. **Suggested modes when attaching** (owner, 2026-12-09)
   - *Result:* The suggestion comes from the tool's hints. For a tool from an outside server, such as MCP or OpenAPI, the hints are untrusted and only prefill the form; the admin saves the final choice.
     - **read-only tool:** `allow` for signed-in roles, `blocked` for the deployment's anonymous role.
     - **destructive tool, or no hint:** `approval` with the admin as approver for signed-in roles, `blocked` for the anonymous role.
     - **app tool:** treated as read-only.
   - Attaching an app as a tool whose own attached tools include one in `approval` mode for the chosen `run_as_role` shows a warning: those calls will be refused inside the nested run (`approval_not_supported_in_app_tool`, P3-04 item 11 and P3-07).

6. **Who approves**
   - *Input:* `approver: "admin" | "end_user"` per attachment. The default is `admin`.
   - *Result:* Stored now and used by step 7:
     - `admin`: requests go to the Admin UI inbox;
     - `end_user`: the person chatting confirms in the chat, the "Ask the end user before running" setting of Copilot Studio.
   - An anonymous role cannot use `end_user` approval, because there is no verified person behind it (`422 end_user_approval_needs_identity`).

### During a run

7. **The toolset is filtered before the model sees it**
   - *Input:* A chat turn by an end user whose roles are A and B (P2 maps the token's roles to app roles).
   - *Result:*
     - For each enabled tool, the role's mode is combined. The least strict mode among the user's roles wins: `allow` over `approval` over `blocked`.
     - With conditions, `allow` from any role wins. Otherwise a call needs approval if any `approval` role's condition matches it.
     - Tools that end up `blocked` are not given to the model at all.
     - Tools that cannot run are also left out: missing credentials, a changed MCP tool, or an `unreachable` server.
     - Each remaining tool becomes a `RunTool` through the registry (P3-02), with the attachment's settings and timeout. Its approval rule is passed to the runtime as a deferred-tool check (Pydantic AI `requires_approval`, or `ApprovalRequired` for conditions).
   - The least strict role wins (owner, 2026-12-09), which matches how knowledge access already works: a user reads a knowledge base if any of their roles may.

8. **A forged call**
   - *Input:* The model calls a tool that was not offered, for example by guessing its name.
   - *Result:* The call is refused with `tool_not_allowed`, the model is told the tool is unavailable, and the call is recorded with that status (the audit log arrives in step 7). The run continues.

9. **Rate limit per tool**
   - *Result:*
     - `calls_per_minute` counts calls of this tool per end user, using P2's limiter. Anonymous visitors count per session.
     - Over the limit, the call returns `tool_rate_limited` with the retry time, and the model tells the user.
     - No limit is set unless the admin sets one, under an operator ceiling.

10. **Readiness**
    - *Result:* The app's readiness list (P2) gains:
      - **warning:** a tool attached and enabled but `blocked` for every role;
      - **blocked:** a tool whose credentials are missing, an MCP tool waiting for re-approval, or an imported OpenAPI operation that was removed by a later update of its document (P3-04, example 5);
      - **warning:** an imported operation that changed in a later update (P3-04, example 5), until an admin opens and saves the attachment again;
      - **warning:** more tools than the suggested count for good model accuracy (example 11).

### Limits

11. **Tools per app**
    - *Result:* At most 30 tools attached per app (owner, 2026-12-09; an operator ceiling). Readiness warns above 20 because accuracy drops with many tools. Model APIs also cap the number of tools per request; OpenAI's cap is 128, as remembered, not verified.
    - The per-run tool call limit from P3-01 becomes a per-app setting under the operator ceiling.

### Implementation notes

- **Until step 7, a call that needs approval is refused** with `approval_not_available`, and the model tells the user. The rule already reaches the runtime (`RunTool.needs_approval`); step 7 replaces the refusal with a pause.
- **An attachment means one source, not just a name.** It stores which plugin, import, server, or app tool it was attached from. Another tool that later takes the same name is not used; the attachment shows as `removed`.
- **Deleting** an import, HTTP tool, MCP server, or app tool also removes its attachments. Renaming an HTTP tool or app tool changes the tool's name, so it has to be attached again.
- **Conditions on lists:** for a list argument, such as the recipients of `send_email`, a rule holds when any element fits it. `contains` looks for an equal element. So `to not_ends_with @example.com` asks for approval when one recipient is outside.
- **A forged call** is recorded with `tool_not_allowed` but not announced in the stream, which would show the chat a name the model made up. The run no longer fails when the model repeats it.
- **Rate limits in nested runs:** an app called as a tool runs as one technical end user, so `calls_per_minute` on its tools is shared by everyone who reaches it that way.
- **`mcp_unavailable` and the other reasons** a tool was left out of a run are stored on the message (`tool_notices`), for admins.
- **API:** `GET …/tools/available` lists what can be attached with the suggested modes; `PUT …/tools/limits` sets the app's tool calls per run.
- **Readiness** codes: `tool_unavailable`, `tool_blocked_for_all_roles`, `tool_changed`, `tool_nested_approval`, and `many_tools`. Their link goes to the app's page until step 9 adds the Tools section.
- **Operator settings:** `APP_MAX_TOOLS` (30), `APP_WARN_ABOVE_TOOLS` (20), and `TOOL_CALLS_PER_MINUTE_CEILING` (none).
- **More error codes:** `tool_not_attached` (404), `invalid_tool_settings`, and `invalid_tool_policy`.

## 3. Access and limits

- Only owners and admins attach tools, set modes, conditions, approvers, and limits.
- End users never choose tools. They get what their roles allow.
- Suggested defaults, under operator ceilings: 30 tools per app; the 30 s timeout and 10 calls per run from P3-01; no per-tool rate limit unless set.

## 4. Not in this step

- Pausing, deciding, resuming, expiring, and the audit log (step 7).
- Showing tool calls and confirmation cards in the chat (step 8). Admin UI pages (step 9).
- Editing arguments before approving (P3's "Later").
- Per-deployment tool policy. Policy is per app role; deployments map their users to those roles.

## 5. Open questions

- None (settled with the owner, 2026-12-09):
  - three modes per role;
  - the least strict role wins;
  - structured approval conditions that fail closed;
  - suggested modes from the tool's hints;
  - 30 tools per app, with a warning above 20.
