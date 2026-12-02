---
name: backend-code-review
description: Use only when the user explicitly asks for a review or audit of backend code under `api/` (pending changes, specific files, or a pasted diff). Do not use for implementation-only requests, diagnosis without review intent, or frontend code.
---

# Backend code review

Review the requested scope for concrete, reproducible defects. `api/AGENTS.md` owns commands and package facts; this skill owns the review workflow and routes to the guides in `docs/`.

## Evidence first

1. Establish the scope and read the relevant diff or files.
2. Read the changed lines, the code that owns their behavior, nearby tests, and the docstrings and comments that define contracts.
3. Trace callers, persistence boundaries, permission checks, and external I/O only where they decide correctness.
4. Report only findings tied to an observable failure, a violated contract, a security boundary, a data-integrity risk, or a demonstrated maintenance problem.

## Rule routing

Read only the guides the diff touches:

- Handlers, application services, ports, adapters, composition root, import contracts: [backend architecture](../../../docs/BACKEND_ARCHITECTURE.md)
- Provider plugins, credentials, Tool Registry, MCP: [plugins and providers](../../../docs/BACKEND_PLUGINS.md)
- Table access outside a repository, retrieval filters: [repositories](../../../docs/BACKEND_REPOSITORIES.md)
- Sessions, transactions, queries, concurrency, raw SQL: [SQLAlchemy](../../../docs/BACKEND_SQLALCHEMY.md)
- Models, indexes, migrations: [database schema](../../../docs/BACKEND_DATABASE_SCHEMA.md)

Always check, whatever the diff:

- End-user identity comes only from the admitted caller identity (verified JWT, or the anonymous site key mapped to the anonymous role).
- Retrieval and tool access respect the role permission filter, applied inside the query.
- No policy value is hard-coded where admin configuration should decide it.
- No credential is logged, traced, or returned.

When no guide applies, review correctness, security, behavior changes, and test evidence directly. Check official documentation only when local code and contracts do not settle framework or library behavior.

## Severity and output

- **P0**: security or privacy exposure (including permission leaks in retrieval or tools), data loss, or a system-wide outage.
- **P1**: user-visible regression, broken authorization, invalid public contract, or failed primary workflow.
- **P2**: concrete correctness, performance, maintainability, or test defect likely to cause wrong behavior.
- **P3**: minor actionable cleanup; omit unless the user asked for a thorough audit.

Lead with findings ordered by severity. For each: file and line, the failing contract or reproduction path, impact, and a concrete fix direction. If there are no findings, say `No issues found.` and state any verification gap. No praise sections, speculative risks, or unsolicited offers to implement fixes.
