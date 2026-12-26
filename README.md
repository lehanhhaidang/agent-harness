<div align="center">

# Agent Harness

**Build AI agents, run them on your own server, and keep a person in charge.**

Give an agent your documents and your tools, then let people reach it on your website, in Telegram or Discord, or through an API.
Draw the fixed parts of a job as a workflow, and let the agent handle the parts that need judgment.

[![CI (api)](https://github.com/lehanhhaidang/agent-harness/actions/workflows/ci-api.yml/badge.svg?branch=develop)](https://github.com/lehanhhaidang/agent-harness/actions/workflows/ci-api.yml)
[![CI (web)](https://github.com/lehanhhaidang/agent-harness/actions/workflows/ci-web.yml/badge.svg?branch=develop)](https://github.com/lehanhhaidang/agent-harness/actions/workflows/ci-web.yml)

[Quick start](#quick-start) · [What it does](#what-it-does) · [How it works](#how-it-works) · [User guide](guide/README.md) · [Modules](docs/modules/README.md)

</div>

![A workflow finds new jobs, lets an agent score each one, and sends a report to Telegram](docs/images/workflow.webp)

<p align="center"><sub>A daily job report: the workflow collects jobs, an agent scores each one, and the report arrives in Telegram. Recorded on sample jobs.</sub></p>

> **Status:** a personal project in active development. There is no release yet, and `develop` is the current version. See [what is not built yet](docs/modules/not-built-yet.md).

## What it does

### One agent, many places

Choose a model, write a prompt, and publish it. The same agent answers in a website widget, on its own chat page, in Telegram and Discord, and through an API. Each place has its own access rules and limits.

![The same question answered in a website widget, a chat page, Telegram, Discord, and a terminal](docs/images/places.webp)

### Answers from your documents, with sources

Upload PDF, Word, Excel, CSV, Markdown, HTML, or text files. The agent searches them by meaning and by exact words, in English, Vietnamese, Chinese, and Japanese. A number after a statement opens the passage it came from.

![An agent answers a question and shows the passage behind its answer](docs/images/knowledge.webp)

### Tools, with a person in charge

An agent can search the web, call an API, run Python in a sandbox, use MCP servers, ask another agent, or start a workflow. Each tool is allowed, blocked, or has to ask first. When it has to ask, the agent stops, waits for a person, and then carries on.

![An agent asks to read a web page, a person approves, and the agent answers](docs/images/approval.webp)

### Workflows for the fixed steps

Build a workflow on a canvas, test one step at a time, and publish a version. It can start on a schedule, from a webhook, a form, a chat message, an event stream, an API call, or an agent. Every run keeps the input and output of each step.

### Know whether a change made it better

Give the agent a list of questions and let another model score the answers. Compare two prompts or two models before anyone sees the change.

![Average scores of two variants, side by side](docs/images/evaluation.webp)

### And also

- **A Setup Agent** in the Admin UI that creates an agent, its knowledge, and its widget by chatting with you.
- **Several workspaces** on one server, with sign-up, quotas, and models lent by the system admin without showing the key.
- **An audit log** of tool calls, approvals, and changes to tools.
- **An interface in English and Vietnamese**, light and dark.

## Quick start

You need Docker with Compose, and an API key of OpenAI, OpenRouter, or another OpenAI-compatible service.

```bash
git clone https://github.com/lehanhhaidang/agent-harness.git
cd agent-harness/docker
cp .env.example .env      # set DB_PASSWORD and REDIS_PASSWORD; leave the rest for now
docker compose up -d --build
```

Open <http://localhost:3000>, then:

1. Create the owner account.
2. Enter your provider key in the Setup Agent's welcome form, and tell it what you want to build. Or do it by hand under **Settings > Model providers** and **Agents**.
3. Open the agent's **Deployments** to put it on a website, a chat page, Telegram, Discord, or behind an API.

The [user guide](guide/README.md) covers every page of the Admin UI.

> [!IMPORTANT]
> The first start creates a master key and keeps it in the `harness-storage` volume. Back that volume up together with the database: without the key, saved provider keys cannot be read.

<details>
<summary><b>Read scanned documents (OCR)</b></summary>

<br>

Start one of the optional readers, then point the API at it in `.env`. Both images are large: about 8 GB for Docling and 32 GB for Unstructured.

```bash
docker compose --profile docling up -d        # or --profile unstructured
```

```env
DOCLING_SERVE_URL=http://docling:5001
# UNSTRUCTURED_API_URL=http://unstructured:8000
```

For scanned Vietnamese text, Unstructured gave the best results in our tests.

</details>

<details>
<summary><b>Open it to the internet</b></summary>

<br>

- Serve it over https, and set `PUBLIC_URL` and `COOKIE_SECURE=true` in `.env`. A Cloudflare Tunnel can be started with `--profile tunnel`.
- Sign-up is off by default. Before turning it on, set quotas under **Settings**.
- Read [access and security](guide/09-access-and-security.md) first.

</details>

## Use it from your project

**On a website.** Copy the code from the widget's deployment page:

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

For signed-in visitors, your server signs a short-lived token, so nobody can change who they are by typing in the chat. Details: [website widget](guide/05-website-widget.md).

**From a server.** Create an API deployment and a key:

```bash
curl https://chat.example.com/v1/chat/messages \
  -H "Authorization: Bearer $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"query": "What is your return policy?"}'
```

Workflows can be called the same way, and offered to MCP clients at `/v1/mcp`. Details: [server API](guide/07-server-api.md).

## How it works

```mermaid
flowchart LR
  people["Website · chat page<br>Telegram · Discord · API"] --> api
  admin["Admin UI"] --> api
  api["api<br>FastAPI"] <--> redis[("Redis<br>queue and live events")]
  redis <--> worker["worker<br>agents, workflows, indexing"]
  api --> pg[("PostgreSQL<br>data, vectors, full text")]
  worker --> pg
  worker --> models["Model providers"]
  worker --> tools["Tools, MCP servers,<br>other services"]
  worker --> sandbox["sandbox<br>model-written Python"]
```

- **The API never waits for a model.** A worker runs the agent and streams the answer through Redis, so a client can reconnect and continue where it stopped.
- **Waiting costs nothing.** A run that waits for a person is saved and frees its worker, even for days.
- **Actions do not repeat by accident.** When a worker dies in the middle of an action, the result is reported as unknown instead of being tried again.
- **Outbound requests are guarded.** Addresses typed by an admin or chosen by a model cannot reach internal services unless the operator allows it.
- **Policies belong to the admin.** Code ships suggested defaults, not fixed rules.

| Part | Built with |
|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy, Celery, Pydantic AI |
| Data | PostgreSQL with pgvector, Redis |
| Web | Next.js, React, TypeScript, Tailwind CSS, TanStack Query, React Flow |
| Quality | Ruff, Pyrefly, import-linter, pytest with Testcontainers, Vitest, Ragas |

## Documentation

| Read | To learn |
|---|---|
| [User guide](guide/README.md) | How to set up and use everything in the Admin UI |
| [Modules](docs/modules/README.md) | What each part does, the techniques behind it, where the ideas came from, and what to know before changing it |
| [Not built yet](docs/modules/not-built-yet.md) | Planned work and known gaps |
| [Backend](docs/BACKEND_ARCHITECTURE.md) and [frontend](docs/FRONTEND_ARCHITECTURE.md) architecture | How the code is organized |
| [Testing](docs/TESTING.md) | How the tests work |

## Development

```text
api/      Python backend and workers
web/      Admin UI and chat widget
docker/   Compose file, environment example, a test host page
docs/     Architecture and modules
guide/    User guide, also the knowledge of the Setup Agent
```

<details>
<summary><b>Backend commands</b> (from <code>api/</code>, needs <a href="https://docs.astral.sh/uv/">uv</a>)</summary>

<br>

```bash
uv sync
uv run ruff format . && uv run ruff check --fix .
uv run pyrefly check
uv run lint-imports
uv run pytest tests/unit
uv run pytest tests/integration     # needs Docker
uv run uvicorn app:create_app --factory --reload
```

</details>

<details>
<summary><b>Web commands</b> (from <code>web/</code>, needs pnpm)</summary>

<br>

```bash
pnpm install
pnpm dev
pnpm lint && pnpm typecheck && pnpm test
pnpm api:generate                   # after `uv run python -m scripts.export_openapi` in api/
```

</details>

Rules for branches, commits, and code are in [AGENTS.md](AGENTS.md), [api/AGENTS.md](api/AGENTS.md), and [web/AGENTS.md](web/AGENTS.md).
