# Backend architecture

The backend uses a ports-and-adapters architecture. Each business capability is a slice. Application services own the use cases and declare ports for everything they need from outside; adapters implement those ports; a thin transport layer admits requests and translates them; one composition root connects the parts. Domain code exists only where business rules are rich enough to deserve it.

Every pluggable capability of the harness (LLM, embedding, rerank, vector store, document parser, moderation, tool, tracing) is an adapter behind a port. See [plugins and providers](BACKEND_PLUGINS.md).

## Layers

Dependencies point toward the application core. Outer layers know about inner ones; inner layers never know about outer ones.

- **Transport** (`controllers/`): FastAPI routers. Admits the caller, validates input, maps it to application inputs, calls one use case, translates application errors into HTTP errors, and serializes the result. No business rules, no persistence.
- **Application** (`services/<area>/`): application services own use cases and orchestration. They work with plain values, the admitted caller identity, domain objects, and the ports they declare. They never import FastAPI, SQLAlchemy, Celery, Redis, configuration, persistence models, transport code, or concrete adapters.
- **Domain** (`domain/<area>/`): aggregates, entities, value objects, and domain services own business state, invariants, transitions, and policies. No external I/O; no dependency on the application layer or infrastructure.
- **Infrastructure**: repositories (`repositories/<area>/`), runtime adapters (`adapters/`), provider plugins (`providers/<kind>/<name>/`), Celery tasks (`tasks/`), and other adapters implement ports over the database, caches, queues, and external services. They depend on the contracts they implement, never on transport.
- **Composition root** (`extensions/`): the only place that chooses implementations, reads configuration, and constructs services. Everything else receives its dependencies.
- **Persistence models** (`models/`): describe tables and nothing else.
- **Shared support** (`libs/`): framework-neutral caller identity and business-agnostic utilities. No product policy.

Import-boundary contracts (`api/.importlinter`) encode these directions and run in lint. Treat a violation as a design problem to fix, not an exception to record.

## Layout

```text
api/
  controllers/
    console/          # Admin UI API (admin session)
    widget/           # end-user API (host-signed JWT or anonymous site key)
  services/<area>/    # use cases, records, ports, errors
  domain/<area>/      # pure business model, only where needed
  repositories/<area>/
  adapters/           # runtime adapters: Redis streams, agent runtime, crypto, rate limiting
  providers/<kind>/<name>/
  tasks/              # Celery entry points (thin)
  models/             # SQLAlchemy mappings
  enums/              # business enums shared by every layer; imports nothing from the project
  configs/            # settings (pydantic-settings)
  extensions/         # composition root, db, redis, celery wiring
  libs/
```

Group code by business capability (for example `knowledge`, `retrieval`, `conversation`, `tool_approval`). Do not create global `entities/` or `services/` buckets that split one business area across the tree.

## Application services

An application module documents its boundary and business rules and contains:

- **Records**: immutable values for inputs and results. Each optional field documents what its absence means.
- **Ports**: `typing.Protocol` interfaces owned by the consumer and named for the role they play: persistence for this use case, a read-only query, a gateway to an external system, or a narrow capability such as encryption or notification. A port's docstring is the contract every adapter honors: owner scope, transaction boundary, the rules it enforces, the concurrency mechanism behind each rule, and the errors it raises.
- **Errors**: one application error base per slice, with specific subtypes carrying user-facing messages. No HTTP status or response shape.
- **Services**: receive ports and plain settings at construction. Every use case takes the admitted caller identity first, derives its scope from it, obtains the facts it needs, invokes domain behavior where it exists, calls ports with explicit owner identifiers, and returns records.

Split a large area into shared contracts, ports, one module per use-case group, and adapters, instead of one large module. A read with no rule beyond owner scoping may be a query port that a repository implements directly; add a service once the read gains rules.

## Application services and domain services

An application service implements a use case: which work happens and in what order. A domain service implements a business operation that has no natural owner among entities and value objects. Calling several repositories or sending a notification is orchestration, not a reason to create a domain service. A named pure function is enough for a small stateless policy.

Domain code must not query or persist data, manage sessions or transactions, enqueue tasks, call models or tools, access caches, or read clocks and configuration. Pass the current time, generated identifiers, and policy values in as arguments. Hiding I/O behind an injected interface does not make it domain logic.

A domain operation may return a plain domain event value. The application service decides how to deliver it, after the state change commits.

## Caller identity

Admission produces a framework-neutral caller identity, a tagged union. Every variant carries `workspace_id`:

- `AdminCaller`: an authenticated admin of the Admin UI.
- `EndUserCaller`: an end user admitted through a verified host-signed JWT, carrying its subject and verified attributes.
- `AnonymousCaller`: a widget visitor admitted through a public site key and origin check, when the deployment lets visitors in.

Application services receive this value first and derive every permission check and every owner scope from it.

## Workspaces (tenant-ready)

The harness is self-hosted, one install per project, but it is built tenant-ready: every owned row and every query carries `workspace_id`. A self-hosted install creates one default workspace at first start, and users never see the concept. Multi-tenant hosting later needs product work (workspace management, sign-up, quotas, stronger isolation), not a rewrite of tables and queries. Never add a code path that reads or writes owned data without a `workspace_id`. Below the transport layer, never read identity from request objects, context variables, or framework globals.

Sharing one install among several workspaces is planned (P8). Until then, keep these rules so it needs no refactor:

- **Two tiers of limits.** The operator sets a ceiling in the environment; a workspace admin sets a value within it in the database. Services read limits through a port that answers for a workspace, never from settings directly.
- **Operator settings stay operator settings.** Anything that protects the install (allowed internal hosts, ceilings, infrastructure URLs) is never editable from a workspace.
- **Every key carries the workspace.** Storage keys (`files/{workspace_id}/…`), cache keys, Redis keys, and rate-limit keys (`ratelimit:{workspace_id}:{app_id}:{end user or IP}`). Nothing cached is shared across workspaces, embeddings included.
- **Usage is recorded per workspace** for every call that costs money (chat, embeddings, later rerank and tools), so quotas and billing can be built on it.
- **Filter by workspace even when the table is already scoped**, such as per-knowledge-base vector tables, as a second guard.

## Adapters

- **Repositories** implement persistence and query ports. Each operation owns its session: a short read or one bounded write transaction. Every statement filters by the complete owner chain. Rows become records before the session closes; sessions, persistence models, and lazy relationships never cross a port. See [repositories](BACKEND_REPOSITORIES.md) and [SQLAlchemy](BACKEND_SQLALCHEMY.md).
- **Provider plugins** implement capability ports over external SDKs and local models. They translate third-party failures into application errors. See [plugins and providers](BACKEND_PLUGINS.md).
- **Celery tasks** receive identifiers, call one use case through the composition root, and keep side effects idempotent.
- One adapter may implement several consumer-owned ports. Extend it instead of adding a parallel query path.

## Consistency

Each repository operation runs in its own session, and no transaction spans a whole use case. A rule that a service checks before a write is therefore not atomic with that write. For every rule that concurrent writers can break, name the mechanism that enforces it and document it on the port:

- **A database constraint** (unique, check, foreign key), translated into the slice's error when violated.
- **A conditional write** guarded by the expected current state or a version, treating zero affected rows as a conflict.
- **A lock** (`SELECT … FOR UPDATE`, or a Redis lock when the critical section spans processes), with a retry or a clear error on conflict.

Examples in this project: an approval decision is a conditional write from `WAITING` to `APPROVED` or `REJECTED`, so two approvers cannot both win; a tool call is executed at most once per idempotency key, enforced by a unique constraint.

## Composition root

Register every application service in the composition root, grouped by business area. Construct concrete adapters there, read configuration there, and pass plain values in. FastAPI handlers obtain use cases through a `Depends` provider exported by the composition root; Celery tasks obtain them through the same root. Nothing else constructs repositories, provider clients, or module-level service instances.

## Transport layer

A handler:

1. Declares admission (admin session, end-user JWT, or anonymous site key), yielding the caller identity.
2. Validates the request with Pydantic and maps it into the use case's input record.
3. Calls exactly one use case obtained from the composition root.
4. Translates application errors into HTTP errors with stable error codes.
5. Serializes the returned records with response schemas. Streaming endpoints emit the documented SSE event union and send a `ping` heartbeat.

## Business rules

- Pass owner identifiers explicitly into every port call.
- Keep external I/O (model calls, tool calls, HTTP, embedding) outside open transactions. Materialize what the I/O needs and close the session first.
- Trigger side effects after the write commits. When delivery must be durable, persist the intent in the same transaction and dispatch it afterward with retries and idempotency (transactional outbox).
- Raise HTTP errors and build responses only in the transport layer.
- Reach another slice through its contracts and ports, never through its repositories or internals.
- **No policy hard-coding:** Policies are data configured by the admin; code holds only suggested defaults.

## Constants conventions

Avoid a global `constants.py` dumping ground. Place each constant in the layer that owns its lifecycle while honoring `api/.importlinter`:

- **Closed string sets** (statuses, error codes, channels, readiness codes): `StrEnum` in `enums/<area>.py`.
- **Pure domain bounds, regexes, and rule tables**: `domain/<area>/`, imported directly by `services/` and Pydantic schemas in `controllers/` instead of repeating literal numbers.
- **Shared SQLAlchemy column lengths**: `models/column_lengths.py`.
- **Business-agnostic technical defaults** (rate-limit key builder, default HTTP timeouts): `libs/`.
- **Infrastructure registries**: Celery app/queue/task names in `adapters/queue/names.py`; Redis key prefixes (no trailing `:`) and pub/sub channels in `adapters/redis_keys.py`.
- **Operator ceilings and runtime tuning**: `configs/<area>.py`, read only at the composition root (`extensions/`) and injected into services.
- **Suggested admin policy defaults**: `services/<area>/contracts.py` (`SUGGESTED_*`), distinct from operator ceilings.
- **Isolated processes (`sandbox_service/`)**: keep cross-process constants isolated and guard parity with a unit contract test (`tests/unit/test_sandbox_contract.py`).

## Boundary contracts

Every new slice adds import-boundary contracts in the same change:

- The application module may not import `fastapi`, `starlette`, `sqlalchemy`, `celery`, `redis`, `configs`, `models`, `repositories`, `providers`, `controllers`, `tasks`, or `extensions`.
- Handlers may not import `models` or `repositories`; they reach persistence only through use cases from the composition root.
- `domain` may import only itself, the standard library, and pure helpers.

Import checks do not detect I/O hidden behind injected capabilities, so review signatures and behavior as well.

## Execution model

- Application services, ports, repositories, and plugins are **synchronous**. Short Admin API handlers are plain `def` functions, which FastAPI runs in its threadpool.
- A chat run executes in a worker and publishes events to **Redis Streams**. The SSE endpoint is a small adapter that relays the stream; the run starts only after the subscription is active. Clients can reconnect and continue from the last event.
- The Pydantic AI agent runtime is async, so the agent-run adapter runs its own event loop inside the worker. Nothing else is async.
- A run that waits for approval holds no worker: its state is in `run_states`, and a new task continues it after the decisions. The `beat` service (exactly one per deployment) sends `approvals.expire` every minute, which applies timeouts and queues again any resume that got lost.

## Review checks

Flag each finding with the rule it violates:

- A handler that touches persistence, queries data, or decides business policy.
- An application module that imports the framework, persistence, configuration, queues, or concrete adapters, or raises HTTP errors.
- Domain code that performs I/O or reads clocks, configuration, or globals.
- A repository operation missing `workspace_id` or another part of the owner chain, or returning persistence models or sessions.
- Identity read from anywhere other than the admitted caller identity.
- A policy value hard-coded instead of read from admin configuration.
- External I/O inside an open transaction, or a side effect triggered before commit.
- A rule that concurrent writers can break with no documented enforcement mechanism.
