# The Setup Agent

The Setup Agent is the assistant in the bottom-right corner of the Admin UI. It sets up chatbots with you by chat and answers questions about Agent Harness from this guide. It is built in: every workspace has one, and only owners and admins see it.

## The first time: entering a provider key

The Setup Agent needs an AI model to work with, so the first time it shows a welcome with a form instead of a chat:

1. Choose the **Provider** (for example OpenAI or OpenRouter). **Where do I get a key?** opens the provider's key page.
2. Paste the **API key**. The field hides what you type.
3. Check the **Model**. It is filled in with a suggestion, such as `gpt-4o-mini`.
4. Click **Check connection**. Agent Harness makes one small request to the provider with this key.
5. When the check passes, click **Save and start**. The chat opens.

The key is encrypted on your server, never shown again, and never sent to the AI. You can see or remove it on **Model providers**. If you would rather not use the form, **I'd rather set it up myself** opens **Model providers**.

The form comes back whenever no provider key can be used, for example after the key was removed.

## Setting up a chatbot by chat

Tell it what you want, for example "Make a support chatbot for my shop". It works step by step:

1. Checks what the workspace already has: providers, agents, and knowledge bases.
2. Creates the agent with a model.
3. Adds a role and writes the prompt with you, then publishes it.
4. Creates a knowledge base, lets the right roles read it, and attaches it to the agent.
5. Turns on the widget for the sites you name and shows the code to paste into your website.

It asks you when a choice is yours, such as a name, a model, or which site may embed the chat.

## What it asks before doing

- Creating or changing something (an agent, a role, a draft prompt, a knowledge base) shows a card with exactly what will be done. Click **Confirm** or **Cancel**.
- Publishing a prompt, letting roles read a knowledge base, and turning on or opening a widget always ask, because they reach real users or change who may read what.
- A provider key is always entered in a secure form, never typed into the chat. If you paste a key into the chat anyway, it does not use it.

Everything it does is in the **Audit log**, under your name.

## Adding documents

The Setup Agent cannot receive files in the chat yet. After it creates a knowledge base, it gives you a link to the knowledge base's page:

1. Open the link and upload your documents there.
2. Go back to the chat and tell it you are done.
3. It checks that the documents are indexed before going on.

See [08-knowledge-bases.md](08-knowledge-bases.md) for file types and how documents are searched.

## What it cannot do

To keep it safe, these are left to you in the Admin UI:

- deleting anything (agents, knowledge bases, documents, roles, keys);
- adding or removing members;
- attaching tools to agents or changing tool policies, MCP servers, and custom tools;
- signing keys, API keys, and rate limits;
- showing any key or secret.

It acts as you: it can never do something you could not do yourself. It cannot change itself either.

## Asking it questions

Ask it how something works, for example "How do I let visitors chat without signing in?". It searches this guide and answers in your language, even though the guide is in English. When the guide does not cover something, it says so.

## Turning it off and choosing its model

On **Model providers**, the **Setup Agent** section has:

- **Show the Setup Agent:** turn it off to hide it from the Admin UI.
- **Provider** and **Model:** the model it thinks with. Leave the model empty to use the first provider that has a key, with that provider's suggested model. A stronger model follows multi-step setups better.

The Setup Agent itself cannot be edited: each new version of Agent Harness brings its own instructions, tools, and guide. Your two settings stay.
