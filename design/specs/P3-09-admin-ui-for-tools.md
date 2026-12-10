# P3-09: Admin UI for tools

**Status:** approved by the owner (2026-12-10).

## 1. Goal

Give admins pages for everything P3 adds, so tools can be set up without calling the API ([P3 step 9](../phases/P3.md#9-admin-ui-for-tools)):
- tool sources and their credentials;
- MCP review;
- the app's Tools section with per-role policy;
- the approval inbox;
- the audit log.

The pages only call the APIs that steps 2 to 7 define, through the generated client.

## 2. Behavior

Sources:
- **The reference platform's web app** (read in its source):
  - Tools are one workspace page with a section per source: built-in, custom APIs, workflows as tools, and MCP. Each source is a card that opens a detail panel.
  - The custom API dialog can fetch a schema from a URL, offers example schemas, edits credentials, and has a **Test** panel that calls an operation with sample values (`tool-provider/api/test/pre`). It opens no conversation.
  - Built-in tools, MCP tools, and workflows as tools have no test button; they are tried in the app's "Debug and Preview" chat, where a real run exists.
  - MCP servers are cards with a modal for URL and headers.
- **Claude for organizations** ([manage tool access](https://support.claude.com/en/articles/13730515-manage-claude-s-tool-access)): per-tool permission is a three-way choice (Always allow, Needs approval, Blocked), grouped by read-only and write tools.
- **Our Admin UI** (`web/`):
  - the workspace menu is Apps, Knowledge, Providers, and Members;
  - an app has Knowledge, Model, Roles, Deployments, Usage, and Settings;
  - forms render from manifest `FormField`s, as the Providers page does;
  - every text is in English and Vietnamese;
  - forms have labels and accessible errors (`web/AGENTS.md`).

### Workspace: Tools

1. **One Tools page with tabs** (owner, 2026-12-10)
   - *Result:* A new workspace menu item **Tools**, between Knowledge and Providers. It has one tab per source:
     - **Built-in:** the native plugins of P3-02 (time, web, Tavily, Brave Search, SearXNG, Wikipedia, knowledge, math, email). Each card shows its tools and "Configured" or "Needs credentials". Opening it shows the credential form from the manifest, with **Check connection**.
     - **MCP servers:** the list from P3-03 with each server's status (active, pending review, needs sign-in, unreachable, changed tools), **Add server**, **Refresh**, **Sign in** for OAuth, and **Delete**.
     - **APIs:** OpenAPI imports and HTTP tools (P3-04). Import from pasted text, a file, or a URL; a preview of operations to keep; auth; and the HTTP tool form.
     - **Apps as tools:** the list and form from P3-04: the app, the role it runs as, the name, and the description.
     - **Code sandbox:** the provider choice (Monty or E2B) and its limits (P3-05).
   - Each list shows where a tool is used ("attached to 2 apps") before it is deleted. Deleting asks for confirmation and names those apps.

2. **Reviewing MCP tools**
   - *Result:*
     - A server's review page lists each tool with its full description and input schema, shown as readable text with nothing summarized, and its hints. Each tool has a checkbox. **Approve selected** calls P3-03's approve endpoint.
     - A `changed` tool shows the old and new definitions side by side, with the differences highlighted, and **Approve change** or **Keep blocked**.
     - New and changed tools add a count to the Tools menu item.

3. **Trying a tool** (owner, 2026-12-10)
   - *Input:* On a tool's detail, **Try it** opens a form built from the tool's parameters. The admin fills it and runs it.
   - *Which tools:* tools that need no chat run: native tools except `search_knowledge`, OpenAPI and HTTP tools, and MCP tools.
     - `search_knowledge` needs the caller's roles, and an app called as a tool needs a calling run (P3-04). Both are tried in the app's console chat ("My chats"), where the run and the member's role are real, as the reference platform does with its preview chat. Their detail shows a link there instead of **Try it**.
   - *Result:*
     - The call goes through the same registry and outbound checks as in a chat, with the workspace's credentials, and shows the result or error code. No conversation is stored.
     - It is recorded in the audit log as `tool_call.tested` by that admin.
     - Tools whose hints mark them destructive ask "This will really run. Continue?" first.
     - The backend adds `POST /console/api/tools/{tool}/try`, owners and admins only.

### App: Tools

4. **The app's Tools section**
   - *Result:* A new item **Tools** in the app's menu, after Knowledge. It lists the attached tools with:
     - their display label and source;
     - a summary of modes per role, for example "Staff: allow · Guest: blocked";
     - the approver;
     - enabled or disabled.
   - **Add tool** opens a picker grouped by source, with a search box. Tools that cannot be attached yet, such as one needing credentials or MCP approval, are shown greyed out with the reason and a link to fix it.

5. **Editing a tool's policy**
   - *Result:* A tool's panel has:
     - **Display label**: optional, the text shown in chat (P3-08).
     - **Who may use it:** a table with one row per role of the app and three choices per row: **Allow**, **Needs approval**, **Blocked**. New attachments are prefilled from the tool's hints (P3-06). A banner says so for tools from outside servers: "Suggested from the server's own hints; check them".
     - **Approval condition** for roles in Needs approval: **Always**, or **Only when** with a rule builder. Each rule picks an argument (from the tool's schema), an operator (only those valid for its type), and a value; rules combine with all or any. A note says "If an argument is missing, approval is required."
     - **Approver:** Admin or End user. End user is disabled for the anonymous role, with the reason.
     - **Timeout for approval**, **Outcome on timeout** (reject or approve), **Call timeout**, and **Calls per minute per user**, each showing the suggested default and the operator ceiling.
     - **Settings**: the tool's per-app settings form (P3-02), for example allowed hosts for `http_request`.
   - Saving validates on the server. Errors such as `invalid_condition` show next to the field.

6. **Readiness and the app's settings**
   - *Result:*
     - The app's readiness list links each tool problem (P3-06) to its row in this section.
     - The app's Settings page gains **Show tool activity in chat** (P3-08), on by default.

### Approvals

7. **The approval inbox**
   - *Result:* A new workspace menu item **Approvals**, with a badge counting pending requests. The page lists pending requests, oldest first, with:
     - the app, the tool's label, the end user (id and name when the token carries one), and the role;
     - the arguments, readable as in P3-08;
     - the waiting time and the time left.
   - Opening a request shows the conversation's last messages, so the admin sees why the call was made. It offers **Approve** and **Reject**, with an optional note sent to the model on reject.
   - Tabs **Pending** and **Decided**. Decided shows who decided, when, the outcome, and the note.
   - A request decided elsewhere meanwhile shows its final state instead of the buttons (`409 already_decided`).
   - The badge and list refresh every 30 s while the page is open, with no push in this step, for the same reasons as P3-08 (owner, 2026-12-10).

### Audit log

8. **The audit log page**
   - *Result:* A new workspace menu item **Audit log**. It shows events from P3-07, newest first, paged, with filters for app, tool, actor, action, and a date range.
   - Each row shows the time, the actor, the action, the tool, and the outcome. Opening a row shows its arguments and error code.
   - The page offers no edit or delete.
   - **Export CSV** of the filtered rows, up to 10,000 rows per export (owner, 2026-12-10). This moves export forward from P3-07's "Not in this step". The backend adds `GET /console/api/audit-events/export`.

### Guide

9. **User guide**
   - *Result:* The guide (dogfood for the Admin UI's own help widget) gets pages in English and Vietnamese for:
     - tools and their sources;
     - per-role policy and approval;
     - the inbox and the audit log;
     - MCP review.
   - The guide's knowledge base is updated by the owner after merge.

### Implementation notes

- **Addresses.** Each tab of Tools has its own page: `/tools`, `/tools/mcp`, `/tools/apis`, `/tools/apps`, and `/tools/sandbox`. A server's review page is `/tools/mcp/{id}`, where the OAuth sign-in returns.
- **Where a tool is used** comes from `GET /console/api/tools/usage`, one list for every source.
- **Try it** calls `POST /console/api/tools/{tool}/try` with the arguments and, for tools that have them, per-app settings for this call only. The other tools answer `422 tool_needs_chat`.
- **A changed MCP tool** has no separate buttons. Checking it approves the new version, and leaving it unchecked keeps it blocked, both with **Approve selected**. That is how the approve endpoint works: it enables exactly the checked tools. When two definitions differ only deep inside a schema, the comparison shows their raw text, so a change is never shown as no change.
- **Updating an OpenAPI import** reads the new document and preselects the operations kept before, marking new ones. It does not list removed and changed operations yet.
- **Values in forms.** Nested arguments and lists of objects are typed as JSON. In the inbox and the audit log they are shown as indented lists.
- **CSV export** puts a quote in front of cells that a spreadsheet would run as a formula, because arguments come from models and end users.
- **The guide** is in English only, like the rest of `guide/`.

## 3. Access and limits

- Only owners and admins see Tools, Approvals, and Audit log. Members see none of them. The menu hides them and the API refuses.
- No new limits. Pages show the limits from steps 2 to 7 and their operator ceilings.

## 4. Not in this step

- Push updates for the inbox; email or messaging alerts for new approvals (P4).
- Editing arguments before approving.
- A conversation browser for admins beyond the inbox's context view.
- Bulk actions in the inbox.

## 5. Open questions

- None (settled with the owner, 2026-12-10):
  - one Tools page with tabs;
  - **Try it** for every tool that needs no chat run; `search_knowledge` and apps as tools are tried in the console chat;
  - CSV export of the audit log now;
  - the inbox refreshes every 30 s.
