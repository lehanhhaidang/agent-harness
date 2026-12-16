# API Agent Guide

Read surrounding module, class, and function docstrings plus non-obvious comments before changing backend behavior. They are local contracts; update them only when their owned behavior changes, and keep them aligned with the current code.

## Commands

Run from `api/` (tool configs live there; Python is pinned to 3.13 in `.python-version`):

- Format and lint: `uv run ruff format . && uv run ruff check --fix .`
- Import boundaries: `uv run lint-imports` (contracts in `.importlinter`)
- Type check: `uv run pyrefly check`
- Unit tests: `uv run pytest tests/unit`; targeted: `uv run pytest tests/unit/<path>`
- Integration tests (need Docker): `uv run pytest tests/integration`
- OpenAPI schema: `uv run python -m scripts.export_openapi` writes `openapi.json`, which the web client is generated from; a unit test fails when it is stale. Handler names are the operation ids, so keep them unique and descriptive.
- Dev server: `uv run uvicorn app:create_app --factory --reload`. Without `HARNESS_SECRET_KEY` (at least 32 characters) in the environment or `api/.env`, a key is generated into `api/storage/secret_key` (git-ignored).

CI (`.github/workflows/ci-api.yml`) runs the same checks. Do not start long-running services as part of routine agent work.

## Architecture and boundaries

Read all of these before modifying backend code:

- [Backend architecture](../docs/BACKEND_ARCHITECTURE.md): layers, ports and adapters, composition root, transport.
- [Plugins and providers](../docs/BACKEND_PLUGINS.md): model, embedding, rerank, vector store, parser, moderation, tool, tracing.
- [Repositories](../docs/BACKEND_REPOSITORIES.md)
- [SQLAlchemy](../docs/BACKEND_SQLALCHEMY.md)
- [Database schema](../docs/BACKEND_DATABASE_SCHEMA.md)

## Additional rules

- Read configuration through `configs.settings`, and only in the composition root. Route every outbound HTTP call (tools, MCP servers, External Knowledge API, provider endpoints set by the admin) through the shared SSRF-safe client.
- Celery tasks are thin adapters: receive identifiers, call one use case, return. Tasks may be retried or redelivered, so their side effects must be idempotent and they must log the affected resource identifiers.
- Reconstruct trusted references from validated database state after every asynchronous boundary (task payloads, SSE events, approval requests). Never trust data carried across that boundary.
- End-user identity comes only from a verified host-signed JWT. Never derive it from chat input or request bodies.

## Typing

- Validate external values at boundaries with Pydantic v2 models or `TypeAdapter`, and construct trusted values only after validation succeeds. Boundaries include requests, tool results, provider responses, Celery payloads, and imported YAML.
- Use `StrEnum` for multiple string alternatives. Single-value `Literal["tag"]` is allowed only as a tagged-union discriminator.
- Model mutually exclusive alternatives with tagged unions. Give each variant a distinct `Literal` tag and only the fields valid for it. Example SSE event: `TextDelta | ToolCallStarted | ApprovalRequired | Done`.
- Treat `T | None` strictly as a union and document what `None` means.
- Use `NewType` to separate identifiers that share a representation in ports and application services (`EndUserId`, `KnowledgeBaseId`, `DocumentId`, …).
- Prefer immutable records (`frozen` dataclasses or Pydantic `frozen=True`) for values that cross a port.

## Code style

Each rule is tagged with its source. **Hard** rules are enforced by lint and fail the check; **soft** rules are project preferences checked in review. Thresholds use the tool defaults unless a source says otherwise. A `# noqa` must name the rule and give the reason on the same line.

Ruff selection, with default thresholds: `B`, `C4`, `E`, `F`, `FURB`, `I`, `N`, `PT`, `SIM`, `UP`, `TID`, `T201`, `G001`, `G003`, `G004`, `S102`, `S110`, `S301`, `S302`, `S307`, `S311`, `S506`, `RUF013`, `RUF019`, `RUF100`, `TRY400`, `TRY401`, `PLC0415`, `C90`, `PLR0911`, `PLR0912`, `PLR0913`, `PLR0915`, `PLR1702`, `BLE`, `ARG`, `ERA`.

- **Imports at module top.** *Hard. PEP 8: "Imports are always put at the top of the file"; ruff `PLC0415`.* A function-level import is allowed only for the reasons the ruff docs list, with a comment saying which: deferring a costly module load (for example a local model library inside a plugin), avoiding a dependency in an environment that lacks it, or breaking a circular import. Treat a circular import as a design problem first; use a local import only when fixing the dependency direction is not possible yet. `TYPE_CHECKING` blocks are fine.
- **Import order.** *Hard. PEP 8 groups; ruff `I`.* Standard library, third party, then local, each group separated by a blank line.
- **Complexity at most 10 per function.** *Hard. Ruff `C901` default `max-complexity = 10`; McCabe's original limit, kept by NIST SP 500-235.* Raise it for one function only with a reason in the `noqa`.
- **Function size limits.** *Hard. Ruff defaults:* at most 5 arguments (`PLR0913`; take an input record instead), 12 branches (`PLR0912`), 50 statements (`PLR0915`), 6 returns (`PLR0911`), 5 nested blocks (`PLR1702`).
- **Prefer early returns over deep nesting.** *Soft. Project preference.*
- **No broad `except`.** *Hard. Ruff `BLE`.* Catch the specific errors you can handle. Only adapters and the transport layer translate unknown failures, and they log with the exception.
- **Logging, not `print`; lazy log formatting.** *Hard. Ruff `T201`, `G004`.* Never log credentials, tokens, or user prompt content unless the admin enabled it.
- **No dead code.** *Hard for commented-out code and unused arguments (ruff `ERA`, `ARG`); soft for "just in case" branches.*
- **No dumping grounds.** *Soft. Project preference.* No `utils.py` or `helpers.py` collecting unrelated functions. Put a helper beside its owner; move it to `libs/` only when it is business-agnostic and used by several slices.
- **Names say what, not how.** *Soft. Ruff `N` checks the casing; the rest is review.* Functions are verbs (`index_document`), records are nouns (`RetrievalResult`).

## Invariants and contracts

- An invariant is a condition that every valid state preserves. Document each invariant in the docstring of the module, class, or function that owns it; use a comment for a local invariant.
- Ports, application services, and repositories document in their docstrings: accepted inputs, required state, results, side effects, raised errors, and which invariants hold after success and after failure. Small private helpers are exempt.
- The harness's central invariant: **an end user sees and affects only what the agent they talk to was given**: its own knowledge bases and the tools an admin attached and did not block. Every port that touches knowledge or tools states how it preserves this invariant. Per-user access returns as the Access module (spec AC-01).

## Skills

The `docs/` guides are authoritative. Use the skills below only for what the guides do not cover; when they conflict, follow `docs/`.

| Task | Skill |
|---|---|
| Review backend code | `backend-code-review` (project skill in `.claude/skills/`) |
| FastAPI mechanics (lifespan, `Depends`, settings, test client) | `fastapi-templates` (ignore its generic CRUD repository; follow `docs/`) |
| Async code, streaming, not blocking the event loop | `async-python-patterns` |
| Pydantic schemas | `pydantic-models-py` |
| Packaging | `uv-package-manager` |
| Tests | `python-testing-patterns`, `pytest-skill` |
| Postgres indexing and performance | `supabase-postgres-best-practices` |
| Compose and health checks | `docker-compose` |
| API and contract design | `api-and-interface-design` |
| Module design and seam placement | `codebase-design`, `improve-codebase-architecture` |
| Simplifying code without changing behavior | `code-simplification` |
| Agent loop, tools, approvals (P3) | `pydantic-ai`, plus the official Pydantic AI docs; `tool-design` for tool descriptions and error messages |
| Sample MCP server (P3) | `mcp-builder` (its bundled evaluator makes billable API calls) |
| Context assembly for model calls | `context-engineering`, `context-fundamentals` |
| RAG (P1) | `rag-engineer`, `hybrid-search-implementation`, `embedding-strategies` |
| Evaluation and tracing (P7) | `llm-evaluation`, `agent-evaluation`, `rag-observability-evals`, `langfuse` |
| Injection defense and agent security (P3, P8) | `prompt-injection-defense`, `llm-app-security`, `ai-agent-security` |
| Prompt caching (P5) | `prompt-caching` |

The agent loop uses Pydantic AI (V2). Do not use `langgraph` or hand-roll a tool-calling loop. Pydantic AI is an adapter detail: application services depend on the harness's own ports and records, never on Pydantic AI types, so the agent runtime stays replaceable. Check the official Pydantic AI docs for current APIs before using one; the skill may lag behind V2.
