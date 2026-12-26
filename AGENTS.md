# AGENTS.md

Dawkeep, a self-hosted platform for AI agents, workflows, and knowledge, with a person in charge. It runs as Docker images, on its own or next to another project. It provides agents with knowledge and tools, human approval, workflows, a chat widget and other channels, evaluation, and an Admin UI.

What each part does, how it works, and what to know before changing it is in [docs/modules/](docs/modules/README.md). Read the module of the feature you are about to change, above all its section "Before you change it". When a module and the code disagree, trust the code and correct the module.

Current state, plans, and specs of work that is not built are not published: they live in the owner's local `notes/`, starting with `notes/HANDOFF.md`. Read that first when it is available.

Layout:

- `api/`: Python backend (FastAPI + Celery). Follow [api/AGENTS.md](api/AGENTS.md).
- `web/`: Admin UI and widget (Next.js). Follow [web/AGENTS.md](web/AGENTS.md).
- `docker/`: compose files and env examples.
- `docs/`: shared architecture rules, and [modules](docs/modules/README.md).
- `guide/`: the user guide, also the knowledge of the Setup Agent.

Follow the nearest scoped `AGENTS.md` for the files being changed. Explicit user instructions take precedence over this file.

## Before backend work

Read:

- [Backend architecture](docs/BACKEND_ARCHITECTURE.md)
- [Plugins and providers](docs/BACKEND_PLUGINS.md)
- [Repositories](docs/BACKEND_REPOSITORIES.md)
- [SQLAlchemy](docs/BACKEND_SQLALCHEMY.md)
- [Database schema](docs/BACKEND_DATABASE_SCHEMA.md)
- [Security](docs/modules/15-security.md), when the change takes an address, a file, a secret, or a request from outside

## Before each step

- Read the module in `docs/modules/`, and research how established platforms handle the topic.
- Write the step's behavior spec in `notes/design/specs/` (local only, see its README) and get the owner's approval before coding.
- Update the module, and the user guide when the Admin UI changes, in the same pull request as the feature.

## Research before memory

- Do not rely on what a model remembers about a library, an API, a price, a limit, or how another product works. Look it up first.
- Look in this order: this repository, the source of the installed version of the library, local clones of reference projects, then the web.
- Ask the owner before searching the web. Say what you want to look up and why.
- In a spec, plan, or proposal, name the source of each claim: read in code, read in documentation, tried out, or our own idea. Mark what was not checked.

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
