# Tools

Tools let an agent do more than write text: look up the time, search the web, read a page, run a calculation, call your own API, or send an email.

A tool works in an agent only after two steps:

1. It is set up for the workspace, on the **Tools** page.
2. It is attached to the agent, on the agent's own **Tools** page, where you decide which role may use it.

## Where tools come from

The **Tools** page has one tab per source.

- **Built-in:** tools that ship with Agent Harness, such as time, web pages, web search, Wikipedia, calculation, email, **Ask the user**, and **Workspace admin**. Some need credentials first: click **Configure**, fill in the form, and click **Check connection**.
- **MCP servers:** outside servers that offer tools (see below).
- **APIs:** your own HTTP APIs.
  - **Import OpenAPI** reads an OpenAPI document from a URL, a file, or pasted text. Keep the operations you need; each becomes a tool.
  - **Add HTTP call** describes a single request by hand: its URL, and the values the model fills in.
- **Agents as tools:** another agent of the workspace that can be asked a question. It answers as the role you choose, whoever asks.
- **Code sandbox:** where the `run_code` tool runs Python written by the model, and its limits.

Each entry shows how many agents use it. Deleting one names the agents that lose it.

## Reviewing the tools of an MCP server

1. On **Tools**, open **MCP servers** and click **Add server**. Enter its URL and how to sign in.
2. If it uses OAuth, click **Sign in** and finish in the browser.
3. On the server's page, read every tool's description. The model follows these texts, so treat them like instructions from a stranger.
4. Check the tools you trust and click **Approve selected**.

A tool that changes after your approval is blocked at once, and the **Tools** menu shows a number. Open the server to compare the approved version with the new one. Check the tool to approve it again, or leave it unchecked to keep it blocked.

## Trying a tool

Click **Try it** next to a tool, fill in the values, and click **Run**. The call is real and uses the workspace's credentials, so a tool marked **Changes things** asks first. The call is written to the audit log.

`search_knowledge` and agents as tools only work in a chat, because they need a real person's role. Try them on **Your chats**.

When an agent has `search_knowledge`, the model is told the name and **Description** of each of the agent's knowledge bases that the user may read, up to 20. A short description, such as "terms and duration per model", helps it choose when to search. A base the user may not read is never named.

## Attaching a tool to an agent

1. In the agent, open **Tools** and click **Add tool**.
2. Choose a tool. If it is greyed out, follow the link to set it up first.
3. Choose what each role may do:
   - **Allow:** the agent uses the tool by itself.
   - **Needs approval:** every call, or only calls that match your rules, waits for a person. See [12-approvals-and-audit-log.md](12-approvals-and-audit-log.md).
   - **Blocked:** the agent does not know the tool exists when it answers this role.
4. Give it a **Name in the chat**, for example "Create a ticket". Users see this name, never the technical one.
5. Click **Attach**.

The first choices are suggested from the tool's own hints. Check them, especially for tools of outside servers. Visitors who did not sign in start as **Blocked**.

The switch next to a tool turns it off without losing its settings. Under **Limits** you set how many tool calls one answer may make.

## Asking the user

With **Ask the user** (`ask_user`), the agent can ask the person chatting before it answers: a yes or no, a choice between a few options, or a short form. The answer goes back to the model, which goes on with it. See [12-approvals-and-audit-log.md](12-approvals-and-audit-log.md#questions-in-the-chat).

The model can never ask for passwords, keys, or other secrets this way. It is not attached to new agents; attach it like any tool.

## Admin tools

**Workspace admin** holds the tools the Setup Agent uses to set up the workspace: see the providers, agents, and knowledge bases; create and change agents, roles, prompts, and knowledge bases; publish prompts; let roles read knowledge; turn a widget on; and save a provider key through a secure form.

- They act as the owner or admin who is chatting, and can do nothing that person could not do in the Admin UI.
- They work only inside the Admin UI: they can be attached only to an agent whose other ways in (widget, chat page, API, use as a tool) are all turned off, and those cannot be turned on while they are attached.
- Changes ask the person chatting to confirm. For each change tool, **Ask before changing** can be turned off. Publishing a prompt, letting roles read knowledge, and opening a widget always ask.
- No admin tool deletes anything, manages members, tools, keys, or limits, or shows a key.

## What users see

Users see a short line for each tool, such as "Searched the web". To hide these lines, open the agent's **Settings** and turn off **Show tool activity in chat**. Requests for approval are always shown.

## When a tool does not work

Open the agent's **Overview**. The readiness checklist says when a tool needs credentials, was not approved, no longer exists, or is blocked for every role, and links to the tool.
