# Overall architecture

**Status:** decided.

## Decisions

- **Distribution.** One Docker image, run as several services with different commands. A host project adds the harness to its own `docker-compose.yml`. Developers who want deep changes fork the repository; development runs from source with `uv run` plus Docker for infrastructure. There is no `pip install` mode.
- **Self-hosted now, hosted service later.** Each project can run its own instance; P8 turns one install into a hosted service that many people sign up for, each with their own workspace. Every owned row and every query carries `workspace_id`; an instance starts with one default workspace. Multi-tenant hosting can be added later without rewriting tables or queries.
- **Services:**
  - `api`: FastAPI. Chat API, SSE relay, Admin API.
  - `worker`: Celery. Ingestion, chat runs, approvals, evaluation, scheduled jobs.
  - `beat`: Celery beat, exactly one. Sends periodic work to the workers, such as expiring approval requests (P3-07).
  - `web`: Next.js. Admin UI and the chat widget.
  - `postgres` (with pgvector) and `redis` (broker, cache, rate limits, event streams).
  - `api`, `worker`, and `beat` share one image.
- **Backend in Python**, frontend in React and Next.js.
- **Everything pluggable is a provider plugin:** models, embeddings, rerankers, vector stores, document parsers, moderation, native tools, tracing. Each capability can run built-in, through an external API, or through MCP where that fits. Stage 1 loads plugins in-process through Python entry points; a separate plugin runtime is optional later.
- **Configuration:** environment variables hold only the master key and infrastructure connections. Everything else lives in the database (the source of truth), is edited in the Admin UI, and can be exported and imported as versioned YAML. Provider credentials are encrypted with the master key.
- **Multilingual and flexible:** no part of the pipeline is tied to one language.
- **No visual workflow builder.** The harness is a component embedded into other applications, not an app-building platform.

## Principles

- **Compose, don't build.** Write only the glue and the parts that make the harness different. Use proven libraries for everything else.
- **Policies are configuration.** Permissions, approvals, rate limits, and timeouts are set by the admin; code ships only suggested defaults.
- **Measure everything.** Each feature comes with a number: evaluation scores, injection block rate, cache hit rate, cost.

## Libraries in use

| Area | Library or approach |
|---|---|
| API | FastAPI, Pydantic v2, SQLAlchemy 2, Alembic |
| Background work | Celery with Redis |
| Agent runtime | Pydantic AI (V2) |
| Database | PostgreSQL first; portable models so MySQL can follow |
| Vectors | pgvector by default, vector store is a plugin |
| Document parsing | Docling |
| Evaluation | Ragas or DeepEval (selectable) |
| Tracing | Langfuse first, via a tracing plugin |
| Frontend | Next.js, TanStack Query, client generated from OpenAPI with `@hey-api/openapi-ts`, Base UI with Tailwind, i18next |

## Out of scope for now

- Visual workflow builder.
- Multi-tenant SaaS features (workspace management, sign-up, quotas): planned for P8.
- Marketplace for third-party plugins.
