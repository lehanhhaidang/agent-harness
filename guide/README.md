# Agent Harness User Guide

This guide explains how to use Agent Harness from its Admin UI. It is written for the people who set up and run chatbots, not for developers of Agent Harness itself. Steps that need a developer of your own website (embedding code, signing user tokens, calling the API from a server) are marked as such.

These pages are also the knowledge base of the Setup Agent, the assistant built into the Admin UI, so each section is written to make sense on its own.

| Page | What it covers |
|---|---|
| [01-getting-started.md](01-getting-started.md) | What Agent Harness is, installing it, first-time setup, finding your way around, and managing members |
| [02-model-providers.md](02-model-providers.md) | Connecting OpenAI or OpenRouter, testing the connection, and what each test result means |
| [03-agents-and-prompts.md](03-agents-and-prompts.md) | Creating a chatbot (agent), its readiness checklist, model, prompt, trying a draft, and usage |
| [04-deployments.md](04-deployments.md) | The three ways people reach a chatbot, and the settings every deployment shares |
| [05-website-widget.md](05-website-widget.md) | Putting the chat on a website, for anonymous visitors or for signed-in users, and how it looks |
| [06-chat-pages-and-members.md](06-chat-pages-and-members.md) | Standalone chat pages, chat-only members, and conversation history |
| [07-server-api.md](07-server-api.md) | Letting a server (for example an n8n workflow or a Telegram bot) chat through the API |
| [08-knowledge-bases.md](08-knowledge-bases.md) | Uploading documents, how they are cut and searched, testing search, and connecting an external knowledge service |
| [09-access-and-security.md](09-access-and-security.md) | What each audience can read, how visitors are identified, rate limits, and backups |
| [10-troubleshooting.md](10-troubleshooting.md) | What each error message means and how to fix it |
| [11-tools.md](11-tools.md) | Setting up tools, reviewing MCP servers, attaching tools to agents, asking the user, and admin tools |
| [12-approvals-and-audit-log.md](12-approvals-and-audit-log.md) | Who must approve a tool call, the inbox, questions in the chat, and the audit log |
| [13-setup-agent.md](13-setup-agent.md) | The Setup Agent: entering a provider key, setting up a chatbot by chat, what it asks first, and its settings |
| [14-connections.md](14-connections.md) | Saving Telegram bots once for the workspace, sending messages from workflows, where bots are used, and the credentials that HTTP requests send |
| [15-evaluation.md](15-evaluation.md) | Scoring an agent on a list of questions, comparing two prompts or models, and what the scores mean |
