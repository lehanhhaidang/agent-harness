# AGENTS.md

Agent Harness, a self-hosted chatbot harness: a service that runs next to another project as a Docker image. It provides an embeddable chat widget (iframe), an Admin UI for configuration, permission-aware RAG, tools with human approval, and evaluation. The design history (component decisions, roadmap, phase plans, behavior specs, decision log) is not published: it lives in the owner's local `notes/design/`, indexed by `notes/PROJECT.md`. When it is available, read the relevant document before changing behavior, and the roadmap to know which phase a task belongs to.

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

## Before each step

- Read the phase plan in `notes/design/phases/` (local only) and research how established platforms handle the topic.
- Write the step's behavior spec in `notes/design/specs/` (local only, see its README) and get the owner's approval before coding.

## Branches and commits

- `develop` is the working branch and the default on GitHub. `main` holds production releases only: it is created at the first release and then updated only by release pull requests from `develop`.
- Never commit straight to `develop` or `main`. Work on a branch cut from `develop` and open a pull request into `develop`.
- Branch names: `<type>/<scope>-<short-description>`, for example `feat/api-model-providers`, `fix/api-refresh-cookie`, `chore/ci-cache`.
- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/): `<type>(<scope>): <summary>`, summary in the imperative, lower case, no trailing period, at most 72 characters. Add a body when the why is not obvious.
- Types: `feat` (new behavior), `fix` (bug fix), `chore` (tooling, dependencies, CI, housekeeping), `docs` (documentation only), `refactor` (no behavior change), `test` (tests only).
- Scopes name the module touched: `api`, `web`, `docker`, `ci`, `docs`, or a backend area such as `auth`, `providers`, `chat`, `rag`. Use the narrowest scope that covers the change; omit it only for repository-wide changes.
- Examples: `feat(providers): add encrypted provider credentials`, `fix(auth): clear cookies when refresh fails`, `chore(ci): pin setup-uv to a release tag`.
- Before opening a pull request, rebase the branch onto the latest `develop`.
- Pull requests are squash-merged once CI is green, so the PR title becomes the single commit on `develop`: write it in the commit format above. The PR description carries the detail: what changed, how it was tested, and what is left out.
- Delete the branch after merging.

## Repository gotchas

- Run backend commands from `api/` with `uv run <command>` (see `api/AGENTS.md`).
- Prefer targeted checks (specific test files, changed paths). Ask the user before running the full test suite or a heavy build.
- `docker/.env.example` holds only what the user must set: the master key and infrastructure connection settings. Everything else is stored in the database and edited in the Admin UI.
- Policies (permissions, tool approval, rate limits, timeouts, …) are configured by the admin. Never hard-code a policy; code may only ship a suggested default.
