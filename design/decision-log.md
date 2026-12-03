# Decision log

| Date | Area | Decision |
|---|---|---|
| 2026-12-02 | Direction | Build a self-hosted chatbot harness for the author's own projects; backend in Python; compose proven libraries instead of building everything. |
| 2026-12-02 | Architecture | One Docker image for `api` and `worker`; Celery with Redis; plugins in-process first; no visual workflow builder. |
| 2026-12-02 | 1. Chat and embedding | Iframe with origin allowlist; host-signed ES256 JWT; SSE with heartbeat; model plugins on official SDKs; configuration in the database with YAML export; encrypted keys; PostgreSQL with pgvector; FastAPI; Admin UI as a separate `web` container; no `pip install` mode. |
| 2026-12-02 | 2. Prompts | Basic and Expert modes; draft, publish, history; one prompt per role; simple variables; playground; tracing through plugins. |
| 2026-12-02 | 3. RAG | General and Parent-child chunking; hybrid search with weights or rerank; full-text with optional `pg_bigm`; hashing and embedding cache; Celery ingestion; External Knowledge API. |
| 2026-12-02 | 4. Tools and evaluation | Native tool plugins plus MCP over HTTP in one Tool Registry; evaluation with Ragas or DeepEval. |
| 2026-12-02 | 5. Permissions | Identity from JWT; metadata pre-filter bound to verified claims; access per knowledge base and per document; anonymous is a configurable role. |
| 2026-12-03 | 6. Injection | Moderation on input and output; injection classifier on questions, chunks, and tool results; scan at ingestion; spotlighting; red-teaming deferred. |
| 2026-12-03 | 7. Approval | Approval per tool call with pause and resume; approve or reject only; idempotency and audit; hardening deferred until evaluation exists. |
| 2026-12-03 | 8. Caching | Caching in model plugins; stable prompt order; common usage format. |
| 2026-12-03 | 9. Routing | Model per app and role; key load balancing; fallback list; difficulty routing deferred. |
| 2026-12-03 | Roadmap | P0–P5, with evaluation in P2 and injection defense before tools. |
| 2026-12-03 | Conventions | Ports-and-adapters backend; English agent docs; tenant-ready `workspace_id`; portable database models, PostgreSQL tested first; code-style rules with sources, enforced by lint. |
| 2026-12-03 | Before P0 | Synchronous core with chat runs streamed through Redis Streams; admin sign-in with Argon2id; owner and admin roles; OpenAI and OpenRouter first; frontend stack chosen. |
| 2026-12-03 | Agent runtime | Pydantic AI replaces the hand-written Function Calling and ReAct loop. |
| 2026-12-03 | Widget embedding | Widget pages send `frame-ancestors` from the app's allowed origins; loader and widget check origin, source window, and message type on every `postMessage`; anonymous sessions must carry an allowed host origin. |
| 2026-12-03 | P0 | Accepted: anonymous and JWT visitors chat with streamed answers, roles get their own prompts, statistics show tokens. The SSRF-safe client and rate limits carry over; the `web` compose service was added right after. |
| 2026-12-03 | Master key | `HARNESS_SECRET_KEY` may stay empty: the first start generates a key and keeps it in the `harness-storage` volume, shared by api and worker; an explicit key wins. The volume is backed up with the database. |
| 2026-12-03 | P1 plan | docling-serve container for PDF and DOCX, light extractors in process; OpenAI and OpenRouter embeddings; one pgvector table per knowledge base; `simple` full-text; weighted hybrid rescored on the candidate set (0.7/0.3); word-boundary tokens; rerank port without a plugin; role-based access pre-filtered in SQL; retrieval on every question with spotlighting and a `retrieval` SSE event; files on the storage volume; retrieval playground. |
| 2026-12-03 | P1 readers and tokens | Built-in reader for TXT, MD, PDF, DOCX, HTML, CSV, XLSX; Docling and Unstructured optional behind compose profiles, chosen per knowledge base; NFC normalization at ingestion and query; script-aware tokens (words, or bigrams for CJK and Thai) shared by full-text and keyword scoring, replacing `\w+`; legacy-font and scanned-PDF warnings. |
| 2026-12-03 | Multi-tenant direction | The goal includes sharing one install among several people (P6), built light first. Done early because it is cheap now and costly later: limits in two tiers (operator ceiling, workspace value) read through a port; operator-only settings never editable by workspace admins; storage keys, caches, Redis keys, and rate-limit keys carry the workspace; usage recorded per workspace for every paid call; queries filter by workspace even inside per-workspace tables. |
| 2026-12-03 | P1 knowledge access | Read access is stored as ID join tables to `app_roles` (per knowledge base, per document as a subset), not role names; narrowing a knowledge base's roles is refused while documents use a removed role; changing the embedding model re-queues every document; upload defaults 15 MB and the built-in reader's seven types, under the operator ceiling. |
| 2026-12-03 | Outbound HTTP | In-process SSRF protection through an `OutboundHttp` port on ssrfguard (pinned, gated by our own tests, replaceable), used by the model SDKs as well; allowed internal hosts are operator settings. An egress proxy with network isolation is added in P6 as a second layer, not instead. |
