# Agents and Prompts

An **agent** is one chatbot. It has a **model**, a **prompt**, the **knowledge bases** it answers from, the **tools** it may use, and **deployments** that let people reach it.

## Creating an agent

1. Open **Agents** and click **Create agent**.
2. Enter a name and choose a model. The agent starts with a short prompt, already published, and opens on its **Prompt** page.

The agent's menu:

- **Overview:** the readiness checklist (below).
- **Prompt:** the agent's prompt, its history, and a chat to try the draft.
- **Model:** the agent's provider and model, and how much of a conversation it remembers.
- **Knowledge:** the knowledge bases the agent searches. See [08-knowledge-bases.md](08-knowledge-bases.md).
- **Tools:** the tools the agent may use. See [11-tools.md](11-tools.md).
- **Deployments:** how people reach the agent. See [04-deployments.md](04-deployments.md).
- **Conversations:** what people asked and how the agent answered.
- **Usage:** messages and tokens per day.
- **Settings:** the agent's name.

## The readiness checklist

The **Overview** lists everything a working chat needs and marks each item **Done**, **Missing**, **Blocked**, or **Warning**, with a **Fix** link. The agent shows **Ready** or **N to fix** on every page and in the agent list.

| Check | What it means when it fails |
|---|---|
| Model | The agent has no model, or its provider is not connected. |
| Published prompt | The agent has no published prompt, so its chats fail. |
| Knowledge indexed | An attached knowledge base has no indexed document yet. |
| Widget entry | A widget lets nobody in: it has neither anonymous access with an allowed origin nor sign-in from your website. |
| Any deployment | A warning only: no deployment is turned on, so end users cannot reach the agent yet. An agent used only in workflows or as a tool needs none. |

When something does not work, start with this checklist.

## Choosing the model

On the agent's **Model** page, choose a **Provider** and enter the **Model** name (for example `gpt-4o-mini`).

## Conversation memory

With each message, the agent reads the earlier part of the same conversation again: the messages, its answers, and the results of tools it used. **Conversation memory (tokens)**, on the agent's **Model** page, is the most it reads. The suggested value is 32,000 tokens; allowed is 1,000 to 500,000.

- When a conversation fills most of that, the agent's model writes a short summary of the older part, right after an answer, so nobody waits for it. From then on the agent reads the summary and the newest messages. Each summary costs one extra model request. Turn off **Summarize older messages** to skip it: the oldest messages are then simply forgotten.
- If the model still refuses a message as too long, the agent tries once more with much less of the earlier conversation. If that fails too, the user is told to start a new conversation or send a shorter message. When this happens often, enter the model's real context window on **Model providers**.
- A summary keeps the main facts, not every detail. The messages themselves stay in the conversation.
- Memory never takes more than half of the model's context window, so an agent on a small model remembers less than the number you enter. See [02-model-providers.md](02-model-providers.md).
- Knowledge base results are not remembered. The agent searches again, so answers follow the current documents and the user's current access.
- A higher number costs more tokens per message in long conversations.

## Writing and publishing the prompt

Open **Prompt**.

- **Draft:** the instructions the chatbot follows. Leaving the field saves the draft. End users never see a draft.
- **Publish** makes the draft a new numbered version (version 1, 2, …) that end users get right away.
- **History** lists published versions. **Restore to draft** copies an old version into the draft; publish it to make it live again.

An agent without a published prompt cannot answer: its chats show "This chat is not set up yet".

## Trying a draft before publishing

The **Try it** panel beside the prompt chats with the saved draft, using the agent's knowledge and tools, before any end user sees it.

- **New chat** starts over. Nothing from this panel is kept.
- Tools that need approval are refused here, since nobody waits for a decision in a trial.

### Variables in a prompt

You can insert these into a prompt:

| Variable | Value |
|---|---|
| `{{user.id}}` | The user's id from your website (signed-in users only). |
| `{{user.name}}` | The user's name, if your website sends it (signed-in users only). |
| `{{user.email}}` | The user's email, if your website sends it (signed-in users only). |
| `{{knowledge}}` | Where the found document excerpts go. Without it, they are added after the prompt. |

A variable without a value becomes empty, for example `{{user.name}}` for an anonymous visitor. Always write the `user.` prefix: `{{name}}` stays empty.

## Different audiences

Everyone who can chat with an agent gets the same prompt, knowledge, and tools. When some users need other answers or must not read some documents, for example staff and customers, create a separate agent for each audience, attach only the knowledge base each may read, and give each its own deployment. See [09-access-and-security.md](09-access-and-security.md).

## Usage

The agent's **Usage** page shows, per day in UTC, over the last 7, 30, or 90 days: messages, failed messages, input tokens, output tokens, and cached tokens.

## Conversations

The agent's **Conversations** page lists what people asked it, last active first. Filter by deployment, day, or failed answers, or search in questions, answers, and user ids.

Open a conversation to read it with the sources, the tools that were called with their data, the model, tokens, and time of each answer. Sources and tools show here even when you hide them from users.

**Add to question set** under an answer keeps the question for an evaluation. See [15-evaluation.md](15-evaluation.md).

- Only owners and admins can read conversations.
- Playground chats, evaluations, workflow runs, and calls from other agents are not listed.
- Conversations are kept until someone deletes them. One that a user deletes is gone here too.

## Deleting an agent

Open the agent's **Settings** page, select **Delete**, and type the agent's name to confirm. Its prompts, deployments, and conversations are deleted with it, and this cannot be undone. The audit log keeps its events.

An agent that something else still uses cannot be deleted. The dialog lists what to change first, with links:

- workflows whose draft or published version uses it, even when the workflow is turned off
- other agents that call it as a tool
- evaluations that are still running
