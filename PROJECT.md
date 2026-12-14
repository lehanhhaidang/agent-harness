# Agent Harness

A chatbot harness that runs next to another project as a Docker image, self-hosted today and, from P8, able to run as a hosted service that many people sign up for. A host project adds a few lines to its `docker-compose.yml`, embeds the chat widget with a script tag, and configures everything else in the Admin UI: model providers, prompts per role, knowledge bases with per-role access, tools with human approval, and evaluation.

The harness is built for the author's own work first: whenever a project needs a chatbot, plug the harness in. Anyone can fork it and adapt it.

## What makes it different

1. **Verified end-user identity.** The host backend signs a short-lived JWT; the harness never trusts identity from chat input.
2. **Permission-aware retrieval.** Every retrieval is filtered by the caller's role inside the vector query, so a user never receives chunks they may not read.
3. **Human approval per tool call.** Tools that act on the outside world pause the run until an approver decides, with idempotency and an audit log.
4. **Everything is measured.** Evaluation, injection block rate, cache hit rate, and cost are first-class features of the self-hosted product.

## Status

| Area | Status | Document |
|---|---|---|
| Overall architecture | Decided | [design/overview.md](design/overview.md) |
| 1. Chat, models, embedding | Decided (host SDK deferred) | [design/components/01-chat-and-embedding.md](design/components/01-chat-and-embedding.md) |
| 2. System prompts | Decided | [design/components/02-system-prompts.md](design/components/02-system-prompts.md) |
| 3. RAG | Decided | [design/components/03-rag.md](design/components/03-rag.md) |
| 4. Tools, agent, evaluation | Decided | [design/components/04-tools-agent-evaluation.md](design/components/04-tools-agent-evaluation.md) |
| 5. Knowledge permissions | Decided | [design/components/05-knowledge-permissions.md](design/components/05-knowledge-permissions.md) |
| 6. Prompt-injection defense | Decided | [design/components/06-prompt-injection.md](design/components/06-prompt-injection.md) |
| 7. Human approval for tools | Decided | [design/components/07-human-approval.md](design/components/07-human-approval.md) |
| 8. Prompt caching | Decided | [design/components/08-prompt-caching.md](design/components/08-prompt-caching.md) |
| 9. Model selection and routing | Decided | [design/components/09-model-routing.md](design/components/09-model-routing.md) |
| Decisions before P0 | Decided | [design/pre-p0-decisions.md](design/pre-p0-decisions.md) |
| Roadmap (P0–P8) | Decided (reordered 2026-12-06 and 2026-12-09) | [design/roadmap.md](design/roadmap.md) |
| P0: running skeleton | Done (2026-12-03) | [design/phases/P0.md](design/phases/P0.md) |
| P1: RAG and permissions | Done (2026-12-05) | [design/phases/P1.md](design/phases/P1.md) |
| P2: deployments and API | Done (2026-12-09) | [design/phases/P2.md](design/phases/P2.md) |
| P3: tools, agent, approval | Planned | [design/phases/P3.md](design/phases/P3.md) |
| P4: agents everywhere | Planned | [design/phases/P4.md](design/phases/P4.md) |
| P5: model operations | Planned | [design/phases/P5.md](design/phases/P5.md) |
| P6: multi-tenant hosting | Planned | [design/phases/P6.md](design/phases/P6.md) |
| P7: measurement | Step 1 done, paused | [design/phases/P7.md](design/phases/P7.md) |
| P8: content defense | Planned | [design/phases/P8.md](design/phases/P8.md) |
| Chat streaming contract | Decided | [docs/CHAT_STREAMING.md](docs/CHAT_STREAMING.md) |
| Widget embedding and origin checks | Decided | [docs/WIDGET_EMBED.md](docs/WIDGET_EMBED.md) |
| Testing strategy | Decided | [docs/TESTING.md](docs/TESTING.md) |
| Coding conventions | Decided | [AGENTS.md](AGENTS.md), [api/AGENTS.md](api/AGENTS.md), [web/AGENTS.md](web/AGENTS.md), [docs/](docs/) |
| Decision log | Ongoing | [design/decision-log.md](design/decision-log.md) |
| Behavior specs | Each step starts with one | [design/specs/](design/specs/README.md) |

## Open questions

- Time budget.
- Server SDK for host projects (Python and Node): deferred until integration work.

## How these documents work

- Each design document starts with its status and decisions; research and sources follow below.
- A decision is recorded as decided only when the project owner approved it. Everything else is marked as a proposal.
- Policies (permissions, approvals, rate limits, timeouts) are admin configuration, never hard-coded.
