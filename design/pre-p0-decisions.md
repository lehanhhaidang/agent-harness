# Decisions before P0

**Status:** decided (2026-12-03).

## 1. Synchronous core, chat runs streamed through Redis

- Application services, ports, repositories, and plugins are synchronous. One style serves both `api` and `worker`.
- A chat run (agent loop, model calls, tools, retrieval) executes in a worker and publishes events to **Redis Streams**. The SSE endpoint is a small adapter that reads the stream and relays it to the widget. The run starts only after the subscription is active, so no early event is lost.
- Benefits: clients can reconnect and resume a stream, and pausing for approval (component 7) uses the same mechanism.
- Short Admin API routes are plain `def` functions; FastAPI runs them in its threadpool.
- The Pydantic AI runtime is async, so the agent-run adapter runs its own event loop inside the worker.
- On Windows, run Celery workers in Docker; Celery does not support Windows.

**Why:** FastAPI recommends plain `def` when unsure and runs it in a threadpool; its official SQL tutorial uses synchronous sessions. Async SQLAlchemy forbids implicit lazy loads and needs one session per task. Celery 5 has no official `async def` tasks. Decoupling the run from the HTTP connection keeps long LLM streams off the API process.

## 2. Admin sign-in

- First start shows a setup page that creates the **owner**; an optional `INIT_PASSWORD` protects that page.
- Email and password sign-in. Email codes and OAuth (GitHub, Google) come later.
- Short-lived access token plus a refresh token, both in `HttpOnly`, `SameSite=Lax` cookies; CSRF protection on state-changing requests; temporary lockout after repeated failures.
- Passwords hashed with **Argon2id**, compared in constant time.
- Roles: **owner** and **admin** only for now. Other roles come later.
- These are accounts of people who configure the harness, separate from end-user roles, which come from the host JWT.

**Why:** OWASP recommends Argon2id for new systems; weaker schemes such as PBKDF2 with low iteration counts are still common in the wild and should not be copied.

## 3. Model providers

See [component 9](components/09-model-routing.md#providers): OpenAI and OpenRouter first, Anthropic built but untested, Ollama later.

## 4. Frontend

- API client generated from FastAPI's OpenAPI schema with `@hey-api/openapi-ts`, with its TanStack Query and Zod plugins.
- TanStack Query for server state; no extra state library until one is needed.
- Base UI with Tailwind, wrapped in a few shared primitives.
- i18next with `react-i18next`.
- Oxlint and Oxfmt if they support the rules in `web/AGENTS.md` (React hooks, `max-lines`, `complexity`, …); otherwise ESLint and Prettier. Verify before setup.

## Sources

- https://fastapi.tiangolo.com/async/
- https://fastapi.tiangolo.com/tutorial/sql-databases/
- https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html
- https://docs.celeryq.dev/en/stable/faq.html
- https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html
- https://pydantic.dev/docs/ai/core-concepts/agent/
