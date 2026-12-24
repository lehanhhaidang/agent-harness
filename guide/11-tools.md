# Tools

Tools let an agent do more than write text: look up the time, search the web, read a page, run a calculation, call your own API, or send an email.

A tool works in an agent only after two steps:

1. It is set up for the workspace, on the **Tools** page.
2. It is attached to the agent, on the agent's own **Tools** page, where you decide what the agent may do with it.

## Where tools come from

The **Tools** page has one tab per source.

- **Built-in:** tools that ship with Agent Harness, such as time, web pages, web search, Wikipedia, calculation, email, and **Ask the user**. Some need credentials first: click **Configure**, fill in the form, and click **Check connection**.
- **MCP servers:** outside servers that offer tools (see below).
- **APIs:** your own HTTP APIs.
  - **Import OpenAPI** reads an OpenAPI document from a URL, a file, or pasted text. Keep the operations you need; each becomes a tool.
  - **Add HTTP call** describes a single request by hand: its URL, and the values the model fills in.
- **Agents as tools:** another agent of the workspace that can be asked a question. It answers with its own prompt, knowledge, and tools.
- **Workflows as tools:** a workflow that an agent can start from a chat (see below).
- **Code sandbox** (under **Settings**): where the `run_code` tool runs Python written by the model, and its limits.

Each entry shows how many agents use it. Deleting one names the agents that lose it.

## Letting an agent start a workflow

1. Publish the workflow and turn it on.
2. On **Tools**, open **Workflows as tools** and click **Offer a workflow**. Say in the description when the agent should start it.
3. Add the tool to the agent on its **Tools** page. Like every tool, it asks for approval unless you change that.

- The model fills in the fields of the workflow's **Start** step. A field that is missing or wrong starts nothing.
- The workflow runs in the background. The agent says that it has started; it does not wait for the result.
- Steps can read who asked: `{{start.caller.user_id}}`, `{{start.caller.attributes}}`, and `{{start.caller.agent_id}}`. They are empty for visitors who are not signed in and for runs that no agent started.
- The workflow does what its steps say, whoever is chatting. Check `start.caller` in the workflow when that matters.
- The run's page names the agent and links to the conversation.
- While a workflow is off or unpublished, agents are not offered it. One that an agent or another workflow uses cannot be deleted.
- Evaluations never start workflows.

## Adding a well-known app

On **Tools**, open **MCP servers** and click **Add app**. The app becomes an MCP server like any other: no tool works until you approve it.

| App | What you need |
|---|---|
| Notion, Linear | An account to sign in with |
| Atlassian (Jira, Confluence) | An account. An organization admin must first allow your site's domain: Atlassian Administration, **Connectors**, **Atlassian MCP server**, **Add domain** |
| GitHub | A personal access token with only the access agents need. An organization may have to allow MCP servers first |
| Gmail, Google Drive, Google Calendar | Your own Google Cloud OAuth client: type **Web application**, with **Use this client for an AI-powered agent** selected and the redirect URI shown in the dialog. Enable the product's API and its MCP service in the same project |

- Agents act as the account that signed in, or as the owner of the token. Prefer an account that sees only what agents should see.
- Signing in needs `PUBLIC_URL` to be set by the operator.
- Some Google actions ask for a confirmation that Agent Harness cannot show. The app uses Google's address for such clients, which leaves those tools out.
- **Slack** is not in the list: its documentation does not confirm that it supports the sign-in Agent Harness requires. To try it, use **Add server** with `https://mcp.slack.com/mcp`, OAuth, and the client ID, secret, and scopes of your internal Slack app.

For any other app, use **Add server**. **Scopes** there is optional; fill it in when the vendor lists the scopes to ask for.

## Reviewing the tools of an MCP server

1. On **Tools**, open **MCP servers** and click **Add server**. Enter its URL and how to sign in. For well-known apps, **Add app** does this for you.
2. If it uses OAuth, click **Sign in** and finish in the browser.
3. On the server's page, read every tool's description. The model follows these texts, so treat them like instructions from a stranger.
4. Check the tools you trust and click **Approve selected**.

A tool that changes after your approval is blocked at once, and the **Tools** menu shows a number. Open the server to compare the approved version with the new one. Check the tool to approve it again, or leave it unchecked to keep it blocked.

## Trying a tool

Click **Try it** next to a tool, fill in the values, and click **Run**. The call is real and uses the workspace's credentials, so a tool marked **Changes things** asks first. The call is written to the audit log.

`search_knowledge` and agents as tools only work in a chat. Try them on **Your chats** or in an agent's **Try it** panel.

When an agent has `search_knowledge`, the model is told the name and **Description** of each of the agent's knowledge bases that the user may read, up to 20. A short description, such as "terms and duration per model", helps it choose when to search. A base the user may not read is never named.

## Attaching a tool to an agent

1. In the agent, open **Tools** and click **Add tool**.
2. Choose a tool. If it is greyed out, follow the link to set it up first.
3. Choose what the agent may do with it:
   - **Allow:** the agent uses the tool by itself.
   - **Needs approval:** every call, or only calls that match your rules, waits for a person. See [12-approvals-and-audit-log.md](12-approvals-and-audit-log.md).
   - **Blocked:** the agent does not know the tool exists.
4. Give it a **Name in the chat**, for example "Create a ticket". Users see this name, never the technical one.
5. Click **Attach**.

A new tool starts as **Needs approval**; loosen it once you trust it, especially for tools of outside servers. Visitors who did not sign in cannot confirm calls themselves, so when a deployment admits them, an admin approves.

The switch next to a tool turns it off without losing its settings. Under **Limits** you set how many tool calls one answer may make.

## Asking the user

With **Ask the user** (`ask_user`), the agent can ask the person chatting before it answers: a yes or no, a choice between a few options, or a short form. The answer goes back to the model, which goes on with it. See [12-approvals-and-audit-log.md](12-approvals-and-audit-log.md#questions-in-the-chat).

The model can never ask for passwords, keys, or other secrets this way. It is not attached to new agents; attach it like any tool.

## Admin tools

The Setup Agent has its own tools to set up the workspace: see the providers, agents, and knowledge bases; create and change agents, prompts, and knowledge bases; publish prompts; turn a widget on; and save a provider key through a secure form. They are not listed on **Tools** and cannot be attached to your agents.

- They act as the owner or admin who is chatting, and can do nothing that person could not do in the Admin UI.
- They work only inside the Admin UI.
- Changes ask the person chatting to confirm. For each change tool, **Ask before changing** can be turned off. Publishing a prompt and opening a widget always ask.
- No admin tool deletes anything, manages members, tools, keys, or limits, or shows a key.

## What users see

Users see a short line for each tool, such as "Searched the web". To hide these lines, open the agent's **Settings** and turn off **Show tool activity in chat**. Requests for approval are always shown.

## When a tool does not work

Open the agent's **Overview**. The readiness checklist says when a tool needs credentials, was not approved, no longer exists, or is blocked, and links to the tool.
