# Agent Harness

A chatbot harness you can run yourself next to your own project, or (later) offer as a hosted service that many people and websites sign up for. You embed a chat widget with a script tag and configure everything else in an Admin UI: model providers, prompts per role, knowledge bases with per-role access, and (as the roadmap progresses) tools with human approval and evaluation.

> **Status:** early and built for the author's own projects first. Today each install serves one workspace (self-hosted). Phases P0 (running skeleton) and P1 (knowledge and permissions) are done; P2 (measurement) is next. Hosting one install for many workspaces, with sign-up and quotas, is P8. See the [roadmap](design/roadmap.md).

## Why

- **Verified end-user identity.** Your backend signs a short-lived ES256 JWT; the harness checks it against your JWKS and never trusts identity typed into the chat.
- **Permission-aware retrieval.** Every search is filtered by the caller's roles inside the SQL query, so a user never receives a chunk they may not read, and the model never sees one either.
- **Answers that cite their sources.** The widget shows which documents an answer drew on, with numbered excerpts and pages.
- **Self-hosted now, a hosted service later.** Every row and every query already carries its workspace, so one install can become a multi-tenant service (P8) without rewriting the data model.
- **Measured, not guessed** (P2). Evaluation, tracing, and cost are meant to be first-class features of the self-hosted product.

## What works today

| Area | Features |
|---|---|
| Chat | Streaming over SSE with reconnect, conversations, per-role prompts with draft, publish, and history, token usage per app |
| Widget | Script loader and cross-origin iframe, origin allowlist, anonymous visitors with a public site key, signed-in visitors with a host JWT, sources under each answer |
| Models | OpenAI and OpenRouter plugins; provider keys encrypted with the master key; an SSRF-safe client for every call to an admin-set URL |
| Knowledge | Knowledge bases with general or parent-child chunks; a built-in reader for PDF, DOCX, XLSX, CSV, TXT, Markdown, and HTML; optional Docling and Unstructured readers with OCR; background indexing |
| Search | Vector (pgvector, HNSW), keyword (our own tokenizer for Vietnamese, English, Chinese, and Japanese), and weighted hybrid scoring; score threshold and top K; external knowledge services over a simple HTTP contract |
| Access | Read access per knowledge base and per document by app role, checked inside every query |
| Admin UI | Setup and sign-in, members, providers, apps and roles, prompt editor, knowledge base wizard with chunk preview, documents and chunks, external connections, a retrieval playground |

## Quick start

Requirements: Docker with Compose, and an OpenAI or OpenRouter API key for chatting.

```bash
git clone https://github.com/lehanhhaidang/agent-harness.git
cd agent-harness/docker
cp .env.example .env      # set DB_PASSWORD and REDIS_PASSWORD; leave the rest for now
docker compose up -d --build
```

Then open <http://localhost:3000>:

1. Create the owner account (first-run setup).
2. Add a provider key under **Model providers**.
3. Create an app, add a role, write and publish its prompt, and choose a model.
4. Optionally create a knowledge base under **Knowledge**, give a role read access, and attach it to the app.
5. Embed the widget (below), or try it on the dev host page: `docker compose --profile dev up -d`, then open <http://localhost:8080>.

`HARNESS_SECRET_KEY` is generated on first start and kept in the `harness-storage` volume. Back that volume up with the database: losing the key makes stored provider keys unreadable.

### Optional document readers

For scanned PDFs, start a reader with OCR and point the API at it in `.env`:

```bash
docker compose --profile unstructured up -d   # or --profile docling
```

```env
UNSTRUCTURED_API_URL=http://unstructured:8000
# DOCLING_SERVE_URL=http://docling:5001
```

Both images are large (several GB). For scanned Vietnamese text, Unstructured gave the best results in our tests ([P1 notes](design/phases/P1.md)).

## Embed the widget

```html
<script src="https://chat.example.com/embed.js"></script>
<script>
  HarnessChat.init({
    appCode: "6u71KdafzPrT",                                         // from the Admin UI
    siteKey: "pk_…",                                                 // anonymous visitors (optional)
    getHostToken: () => fetch("/chat-token").then((r) => r.text()), // signed-in visitors (optional)
  });
</script>
```

Add your page's origin to the app's allowed origins. For signed-in visitors, your backend returns a short-lived ES256 JWT with the issuer, audience, and roles claim configured on the app, and serves its public key as a JWKS. Details: [docs/WIDGET_EMBED.md](docs/WIDGET_EMBED.md).

## Architecture

```text
host page ──script──▶ web (Next.js: Admin UI + widget) ──▶ api (FastAPI) ──▶ PostgreSQL + pgvector
                                                              │      ▲
                                                              ▼      │ SSE via Redis Streams
                                                            Redis ◀── worker (Celery: chat runs, indexing)
                                                              ▲
                                                              └──── beat (one only: approval timeouts)
```

- `api/`: Python 3.13, FastAPI, SQLAlchemy, Alembic, Celery, Pydantic AI. Ports and adapters: use cases in `services/`, infrastructure in `adapters/` and `repositories/`, wiring in `extensions/application_services.py`. See [docs/BACKEND_ARCHITECTURE.md](docs/BACKEND_ARCHITECTURE.md).
- `web/`: Next.js (App Router), TypeScript, TanStack Query, a client generated from the API's OpenAPI schema. See [docs/FRONTEND_ARCHITECTURE.md](docs/FRONTEND_ARCHITECTURE.md).
- `docker/`: the compose file, the env example, and the dev host page.
- `design/`: the design behind every decision: [overview](design/overview.md), [components](design/components/), [phase plans](design/phases/), [decision log](design/decision-log.md), and [behavior specs](design/specs/README.md).

## Development

Backend (from `api/`, needs [uv](https://docs.astral.sh/uv/)):

```bash
uv sync
uv run ruff format . && uv run ruff check --fix .
uv run pyrefly check
uv run lint-imports
uv run pytest tests/unit
uv run pytest tests/integration     # needs Docker (testcontainers)
uv run uvicorn app:create_app --factory --reload
```

Web (from `web/`, needs pnpm):

```bash
pnpm install
pnpm dev
pnpm lint && pnpm typecheck && pnpm test
pnpm api:generate                   # after `uv run python -m scripts.export_openapi` in api/
```

Contributor rules (branches, commits, specs, coding style) are in [AGENTS.md](AGENTS.md), [api/AGENTS.md](api/AGENTS.md), and [web/AGENTS.md](web/AGENTS.md).

## Roadmap

| Phase | Scope | Status |
|---|---|---|
| P0 | Running skeleton: chat, widget, JWT, Admin UI | Done |
| P1 | Knowledge bases, hybrid search, per-role access, citations | Done |
| P2 | Deployments and API: headless API, standalone chat page, rate limits | Done |
| P3 | Tools, agent, and human approval (MCP over HTTP) | Next |
| P4 | Agents everywhere: setup agent, scheduled agents, canvas workflows, channel connectors, Agent Harness as an MCP server | |
| P5 | Model operations: fallbacks, key rotation, caching statistics | |
| P6 | Multi-tenant hosting: one install as a hosted service, with sign-up, workspaces, and quotas | |
| P7 | Measurement: evaluation with Ragas, prompt and model comparison, Langfuse tracing | Step 1 done, paused |
| P8 | Content defense: moderation and prompt-injection checks | |

Details and "done when" criteria: [design/roadmap.md](design/roadmap.md).
