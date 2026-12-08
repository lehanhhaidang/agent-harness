# Beso Harness User & Admin Guide

Welcome to the **Beso Harness** user guide. This `guide/` folder explains how to run Beso Harness, configure chatbots in the Admin UI, connect the chat widget to your website (both **anonymous** visitors and **signed-in users with role-based access**), manage knowledge bases, and troubleshoot common issues.

These files are also designed as **dogfood documentation for the Beso Harness RAG agent**: upload them to a Knowledge Base in the Admin UI to test document ingestion, hybrid search, role-based access control, and widget citations.

## Guide Contents

| File | What It Covers |
|---|---|
| [01-getting-started.md](01-getting-started.md) | Starting Beso Harness with Docker, first-run Admin UI setup, signing in, and managing workspace members |
| [02-model-providers.md](02-model-providers.md) | Adding OpenAI or OpenRouter API keys, testing connections, and how embeddings share provider keys |
| [03-apps-roles-and-prompts.md](03-apps-roles-and-prompts.md) | Creating an app, adding roles, writing & publishing prompts, prompt variables, and viewing usage statistics |
| [04-connecting-the-widget.md](04-connecting-the-widget.md) | Embedding the widget on a website, Anonymous mode (`siteKey`), Signed-in mode (ES256 JWT & roles), theming, and testing on `devhost` |
| [05-knowledge-bases-and-rag.md](05-knowledge-bases-and-rag.md) | Creating Knowledge Bases, chunking & OCR readers, managing documents, retrieval settings, citations, Playground, and External Knowledge APIs |
| [06-access-control-and-security.md](06-access-control-and-security.md) | Setting Knowledge Base and Document role permissions, multi-role access, origin allowlists, and backing up your secret key |
| [07-troubleshooting-and-faq.md](07-troubleshooting-and-faq.md) | Solutions for common widget, JWT/JWKS, provider, OCR, and Admin UI errors |
| [08-whats-next-roadmap.md](08-whats-next-roadmap.md) | What works today (P0 & P1) and upcoming features (Deployments, Headless API, Ragas evaluation, Tools & Approval) |
| [09-headless-api.md](09-headless-api.md) | Calling an app from a server with API keys: blocking and streaming modes, identity modes, timeouts |

## Quick Dogfood Setup (Testing the RAG Agent)

1. Open the Admin UI (`http://localhost:3000`) and go to **Knowledge → Create**.
2. Upload the Markdown files from `guide/` using **General** chunking (default `500` characters, `50` overlap) and the **Built-in** reader.
3. Under **Access / Roles**, grant read access to a role (or put `06`–`08` in a separate `admin`-only Knowledge Base to test role isolation).
4. Attach the Knowledge Base(s) to your App and ask questions in the **Retrieval test** playground or in the embedded chat widget.
