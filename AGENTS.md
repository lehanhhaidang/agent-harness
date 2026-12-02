# AGENTS.md

Chatbot harness: a self-hosted service that runs next to another project as a Docker image. It provides an embeddable chat widget (iframe), an Admin UI for configuration, permission-aware RAG, tools with human approval, and evaluation. [PROJECT.md](PROJECT.md) indexes the design; each component's decisions live in `design/`. Read the relevant document before changing behavior, and the [roadmap](design/roadmap.md) to know which phase a task belongs to.

Layout:

- `api/`: Python backend (FastAPI + Celery). Follow [api/AGENTS.md](api/AGENTS.md).
- `web/`: Admin UI and widget (Next.js). Follow [web/AGENTS.md](web/AGENTS.md).
- `docker/`: compose files and env examples.
- `docs/`: shared architecture rules.

Follow the nearest scoped `AGENTS.md` for the files being changed. Explicit user instructions take precedence over this file.

## Before backend work

Read:

- [Backend architecture](docs/BACKEND_ARCHITECTURE.md)
- [Plugins and providers](docs/BACKEND_PLUGINS.md)
- [Repositories](docs/BACKEND_REPOSITORIES.md)
- [SQLAlchemy](docs/BACKEND_SQLALCHEMY.md)
- [Database schema](docs/BACKEND_DATABASE_SCHEMA.md)

## Repository gotchas

- Run backend commands from `api/` with `uv run <command>` (see `api/AGENTS.md`).
- Prefer targeted checks (specific test files, changed paths). Ask the user before running the full test suite or a heavy build.
- `docker/.env.example` holds only what the user must set: the master key and infrastructure connection settings. Everything else is stored in the database and edited in the Admin UI.
- Policies (permissions, tool approval, rate limits, timeouts, …) are configured by the admin. Never hard-code a policy; code may only ship a suggested default.
