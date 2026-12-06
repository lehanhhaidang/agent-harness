# What's Next: Product Roadmap

Beso Harness is developed in incremental phases. Phases **P0** and **P1** are complete and working today; Phases **P2–P8** are planned next.

## Available Today (P0 & P1)

- **Chat & Widget (P0):** Streaming answers over SSE with reconnect/stop, cross-origin iframe widget with `postMessage` origin checks, anonymous visitors (`siteKey`), host-signed ES256 JWTs (`JWKS`), per-role prompts (draft, publish, history, rollback), OpenAI & OpenRouter providers with encrypted keys, and daily usage statistics.
- **RAG & Permissions (P1):** Knowledge Bases with General and Parent-child chunking, Built-in + optional Docling/Unstructured OCR readers, multilingual hybrid search (Vietnamese, English, Chinese, Japanese), SQL role-based access control at Knowledge Base and Document levels, numbered widget citations, External Knowledge APIs, and the Retrieval Playground.

## Upcoming Phases (P2–P8)

- **P2 — Deployments & Headless API:**
  - Multiple **Deployments** per App (`widget`, `console`, `standalone`, `api`), each with its own access rules and rate limits.
  - **Browser-generated ES256 signing keys** in the Admin UI (so host backends don't need to host a JWKS endpoint), **Direct vs. Explicit role mapping**, a dry-run **Token Inspector**, and **Copy prompt for AI** integration snippets.
  - **Conversation history reload** in the widget and a **Standalone Chat Page** (`/s/{code}`, public or private).
  - **Headless API (`/v1`)** with hashed API keys (`beso_sk_...`), `blocking` JSON (for n8n/Telegram workflows) and `streaming` SSE modes, plus sliding-window **rate limits**.
- **P3 — Measurement:**
  - Automated evaluation using **Ragas** (faithfulness, context recall, answer relevancy) on uploaded or auto-generated `.xlsx` datasets, side-by-side prompt/model comparison, and **Langfuse** tracing.
- **P4 — Content Defense:**
  - Input/output moderation plugins (keywords, OpenAI Moderation, custom endpoints) and prompt-injection classifiers on questions, RAG chunks, and tool results.
- **P5 — Tools, Agent & Human Approval:**
  - Native tool plugins and **MCP servers over HTTP** with per-role policies, **human-in-the-loop approval** (pause/approve/reject/timeout), idempotency keys, and an audit log.
- **P6 — Agents Everywhere:**
  - A built-in **Setup Agent** inside the Admin UI (`console` deployment) that helps configure providers, apps, and Knowledge Bases through chat, plus scheduled/background agents and a native **Telegram** connector.
- **P7 — Model Operations:**
  - Multi-key round-robin load balancing with cooldowns, fallback model lists, prompt caching statistics, and Anthropic plugin verification.
- **P8 — Multi-Tenant Hosting:**
  - Shared hosting for multiple workspaces with sign-up, invitations, workspace switching, and storage/token quotas.
