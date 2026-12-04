# Roadmap

**Status:** decided (2026-12-03). P0 done on 2026-12-03 ([acceptance](phases/P0.md#acceptance-2026-12-03)). P1 done on 2026-12-05 ([acceptance](phases/P1.md#acceptance-2026-12-05)).

Each phase is usable on its own and builds on the previous one. Evaluation comes early because routing, approval hardening, and the injection block rate all wait for measurements. Injection defense comes before tools, because tools act on the outside world.

| Phase | Scope | Done when |
|---|---|---|
| **P0. Running skeleton** | Repo and `docker-compose` (`api`, `worker`, `web`, `postgres`, `redis`); FastAPI, SQLAlchemy, Alembic; master key and encrypted credentials; in-process plugin registry; OpenAI and OpenRouter model plugins; chat over SSE with `ping` through Redis Streams; conversation storage; JWT (ES256, JWKS) and the anonymous role; widget loader, iframe, and origin allowlist; Admin UI with setup, sign-in, provider keys, model choice; Basic prompts per role with draft, publish, history; stable prompt order; basic token statistics | A test page embeds the widget; anonymous and JWT users can chat; each role gets its own prompt |
| **P1. RAG and permissions** | Knowledge bases with Docling, General and Parent-child chunks, embedding plugin; weighted hybrid search, full-text (`pg_bigm` optional), rerank; hashing and embedding cache; Celery ingestion; access per knowledge base and document, filtered by JWT claims inside the query; External Knowledge API; spotlighting of retrieved content; playground | Demo: user A cannot retrieve user B's documents; answers cite their sources |
| **P2. Measurement** | Evaluation with Ragas or DeepEval, `.xlsx` datasets, Celery runs; answer and retrieval metrics; prompt version comparison; Langfuse tracing plugin | A sample question set produces faithfulness and context recall scores; two prompt versions can be compared |
| **P3. Content defense** | Moderation on input and output (keywords, OpenAI Moderation, API extension) with buffered output checks; injection classifier plugin for questions and chunks; chunk scanning at ingestion with admin review | Block rate measured on a sample attack set |
| **P4. Tools, agent, approval** | Tool Registry with native plugins and MCP over HTTP (pinned descriptions); Pydantic AI agent runtime; per-role tool policy; approval per tool call (pause, store, resume, approve or reject, timeout); idempotency keys and audit log; injection checks on tool results; agent metrics | A sample refund tool: a role without permission cannot call it, a permitted role must pass approval, every call is in the audit log |
| **P5. Model operations** | Default models per type and auxiliary model slots; key load balancing with cooldown; fallback list; cache hit and savings statistics; caching parameters in model plugins; Anthropic plugin tested | Chat keeps working when the primary key or model fails; statistics show cache hits |
| **P6. Multi-tenant hosting** | One install shared by several people, each with their own workspace: a platform operator role apart from workspace owners; sign-up, invitations, workspace creation and switching in the Admin UI; quotas on storage, documents, and tokens built on the usage already recorded; egress proxy with network isolation as a second layer behind the SSRF-safe client; fair Celery queues so one workspace's ingestion does not starve others; optionally PostgreSQL row-level security. Revisit one pgvector table per knowledge base once table counts grow | Two workspaces on one install: neither can see the other's apps, documents, conversations, or usage; a workspace over quota is refused; an admin-set URL cannot reach internal services |

## Deferred

- Routing by difficulty (component 9).
- Approval hardening (component 7).
- Red-teaming with garak or promptfoo (component 6).
- Harness as an MCP server, OpenAPI-imported tools, MCP over stdio (component 4).
- Host SDK on PyPI and npm, widget theming beyond CSS variables (component 1).
- Block-based prompts, richer template syntax (component 2).
- Separate plugin runtime process; `lite` and `full` deployment profiles.
- Ollama plugin testing; MySQL support testing.
