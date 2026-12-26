# Modules

What each part of the project does, how it works, and where the ideas came from. Written from the code as of 2026-12-26.

| # | Module | In one line |
|---|---|---|
| 1 | [Platform](01-platform.md) | API, workers, database, plugins, safe outbound HTTP |
| 2 | [Accounts and workspaces](02-accounts-and-workspaces.md) | Sign-in, roles, sign-up, system admin, quotas |
| 3 | [Model providers](03-model-providers.md) | Keys and models for chat, embedding, and rerank |
| 4 | [Agents and chat](04-agents-and-chat.md) | Prompts, streaming answers, memory, conversations |
| 5 | [Knowledge and RAG](05-knowledge-and-rag.md) | Reading documents, searching them, citing sources |
| 6 | [Tools and MCP](06-tools-and-mcp.md) | What an agent can do besides talking |
| 7 | [Approvals and audit log](07-approvals-and-audit.md) | A person decides before a risky action |
| 8 | [Deployments](08-deployments.md) | Widget, chat pages, API, rate limits |
| 9 | [Messaging channels](09-messaging-channels.md) | Telegram and Discord |
| 10 | [Workflows](10-workflows.md) | Fixed steps on a canvas, started in many ways |
| 11 | [Service integrations](11-service-integrations.md) | Notion, Google, X, and saved credentials |
| 12 | [Setup Agent](12-setup-agent.md) | An assistant that configures the workspace |
| 13 | [Evaluation](13-evaluation.md) | Scoring answers and comparing variants |
| 14 | [Web app](14-web-app.md) | The Admin UI and the chat interface |
| 15 | [Security](15-security.md) | Rules for addresses, files, secrets, and requests, with a checklist for any project |

Planned work and known gaps: [Not built yet](not-built-yet.md).

## How to read a module

Each file has the same parts: what it does, the technology and techniques with the reason for each, where the code is, what to know before changing it, and the sources. **Our own choices** marks ideas that were not taken from anywhere.

Starting work on a feature: read its file, then **Before you change it**, then the code it points to.

## Keeping it current

- Describe what the code does today, not its history.
- Change the module file in the same pull request as the feature.
- Numbers are suggested defaults unless the text says otherwise. An admin or the operator can change most of them.
