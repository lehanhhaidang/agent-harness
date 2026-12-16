# Agents, Roles, and Prompts

An **agent** is one chatbot. It has a default model, a set of **roles** (types of end users), a **prompt** for each role, the **knowledge bases** it answers from, and **deployments** that let people reach it.

## Creating an agent

1. Open **Agents** and click **Create agent**.
2. Enter a name. The agent opens on its **Overview**.

The agent's menu:

- **Overview:** the readiness checklist (below).
- **Roles & prompts:** roles and their prompts.
- **Model:** the agent's default provider and model.
- **Knowledge:** the knowledge bases the agent searches. See [08-knowledge-bases.md](08-knowledge-bases.md).
- **Deployments:** how people reach the agent. See [04-deployments.md](04-deployments.md).
- **Usage:** messages and tokens per day.
- **Settings:** the agent's name.

## The readiness checklist

The **Overview** lists everything a working chat needs and marks each item **Done**, **Missing**, **Blocked**, or **Warning**, with a **Fix** link. The agent shows **Ready** or **N to fix** on every page and in the agent list.

| Check | What it means when it fails |
|---|---|
| Model | A role has no model, or its provider is not connected. |
| Published prompt | A role has no published prompt, so chats with that role fail. |
| Knowledge readable | No role of this agent can read an attached knowledge base. |
| Knowledge indexed | An attached knowledge base has no indexed document yet. |
| Deployment roles | A deployment gives a role that is not ready. |
| Widget entry | A widget lets nobody in: it has neither anonymous access with an allowed origin nor sign-in from your website. |
| Any deployment | No deployment is turned on. |

When something does not work, start with this checklist.

## Choosing the model

On the agent's **Model** page, choose a **Provider** and enter the **Model** name (for example `gpt-4o-mini`). Every role uses it unless the role sets its own.

## Roles

Roles let different end users get different prompts, models, and knowledge. For example, `guest` for anonymous visitors, `customer` for signed-in customers, and `staff` for employees.

1. Open **Roles & prompts**.
2. Enter a **New role name** using lower-case letters, digits, `-`, or `_`, and click **Add role**.

Each role in the list shows its **Effective model** (its own or the agent's) and **Used by** (the deployments that give this role).

Things to know:

- A role is only usable once it has a **published** prompt. A chat with a role that has no published prompt shows "This chat is not set up yet". Agent Harness never falls back to another role's prompt.
- You cannot delete a role that a deployment uses for anonymous visitors. Choose another role there first.
- Deleting a role deletes its prompt and history, and deployments that gave it stop giving it.

## Writing and publishing a prompt

Click a role to open its page.

- **Model:** leave the provider empty to use the agent's model, or choose one for this role.
- **Prompt:** the instructions the chatbot follows for this role.
  - **Save draft** keeps your work. End users never see a draft.
  - **Publish** makes the draft a new numbered version (version 1, 2, …) that end users get right away.
  - **History** lists published versions. **Restore to draft** copies an old version into the draft; publish it to make it live again.

## Trying a draft before publishing

The **Try it** panel on a role's page chats with the saved draft, using the agent's knowledge and tools, before any end user sees it.

- **Chat as** picks the role to try.
- **New chat** starts over. Nothing from this panel is kept.
- Tools that need approval are refused here, since nobody waits for a decision in a trial.

### Variables in a prompt

You can insert these into a prompt:

| Variable | Value |
|---|---|
| `{{user.role}}` | The role of the person chatting. |
| `{{user.id}}` | The user's id from your website (signed-in users only). |
| `{{user.name}}` | The user's name, if your website sends it (signed-in users only). |
| `{{user.email}}` | The user's email, if your website sends it (signed-in users only). |
| `{{knowledge}}` | Where the found document excerpts go. Without it, they are added after the prompt. |

A variable without a value becomes empty, for example `{{user.name}}` for an anonymous visitor. Always write the `user.` prefix: `{{name}}` stays empty.

## Usage

The agent's **Usage** page shows, per day in UTC, over the last 7, 30, or 90 days: messages, failed messages, input tokens, output tokens, and cached tokens.
