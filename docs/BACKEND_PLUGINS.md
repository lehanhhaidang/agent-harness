# Plugins and providers

Every pluggable capability is a **port** owned by the application layer and implemented by **provider plugins**. The admin chooses and configures providers in the Admin UI; code never hard-codes which provider is used.

## Plugin kinds

| Kind | Port responsibility | Examples |
|---|---|---|
| `model` | Chat completion with streaming and tool calls; reports usage, including cache read/write tokens | OpenAI, OpenRouter (tested first), Anthropic, Ollama (later) |
| `embedding` | Embed documents and queries | OpenAI, Cohere, local bge-m3 |
| `rerank` | Score candidates against a query | bge-reranker, Cohere, Jina |
| `vector_store` | Upsert, delete, vector search, full-text search, metadata pre-filtering | pgvector (default) |
| `parser` | Turn a source file into structured text for chunking | Docling |
| `data_source` | List and fetch documents from an external system | later |
| `moderation` | Check inputs, outputs, RAG chunks, or tool results; return a verdict | keywords, OpenAI Moderation, API extension, injection classifier |
| `tool` | Native tools callable by the agent | host-specific tools |
| `channel` | Check credentials of a messaging platform account, prepare and send messages, list recent chats; later receive and show buttons (spec P4-08) | Telegram |
| `code_sandbox` | Run model-written Python apart from the harness, with limits | Monty (built-in `sandbox` service), E2B |
| `tracing` | Export traces | Langfuse, LangSmith, Opik, Phoenix |

MCP servers are not plugins. They are a second tool source that the Tool Registry adapts to the same tool port.

## Agent runtime (Pydantic AI)

The agent loop runs on Pydantic AI, inside an infrastructure adapter behind the harness's agent-run port. Application services never import Pydantic AI.

- **Models:** each `model` plugin produces a Pydantic AI model, either by wrapping a built-in provider (`openai:`, `openrouter:`, `anthropic:`, `ollama:`) or by subclassing `pydantic_ai.models.Model` for a provider without one. The plugin still owns credentials, parameter schema, error translation, and usage normalization.
- **Tools:** the Tool Registry hands the adapter one toolset per run, containing only the attached tools the app did not block. MCP tools are `RunTool`s like any other; `adapters/mcp` speaks Streamable HTTP with the official MCP SDK.
- **Approvals:** the adapter marks a tool as requiring approval according to the admin's policy (`requires_approval`, or `ApprovalRequired` for argument-based conditions). A paused run returns its deferred tool requests; the adapter stores the serialized conversation and an approval request, and a Celery task resumes the run with the decision. The decision is authorized by the harness, never taken from client-submitted history.
- **Limits:** every run sets usage limits (requests, tool calls) from admin configuration.
- **Events:** the adapter maps Pydantic AI stream events to the harness's SSE event union and publishes them.

## Contract of a plugin

Each plugin package provides:

- **A manifest** (Pydantic model, also exportable as YAML): kind, name, version, a **credential schema**, and a **parameter schema**. The Admin UI renders forms from these schemas; no provider-specific UI code.
- **An implementation** of the kind's port, using the provider's official SDK where one exists.
- **Error translation**: SDK and network failures become the port's documented errors (authentication, rate limited, quota exceeded, invalid request, unavailable). Fallback models and load balancing (3.9) depend on these categories.
- **Normalized results**: plain records defined by the port, such as usage with input, output, cache-read, and cache-write tokens. Never leak SDK types across the port.

A plugin never reads configuration, environment variables, or the database. It receives decrypted credentials and validated parameters at construction from the composition root.

Embedding plugins use the credentials of the model provider with the same name (an OpenAI key saved for chat also embeds); they have no credential schema of their own.

A plugin that makes HTTP calls sends them through the client it is handed, built by the guarded `OutboundHttp` (`libs/outbound_http.py`), so an admin-set URL cannot reach internal addresses. A plugin whose SDK cannot take that client may only call a fixed endpoint.

## Registry and loading

- **Stage 1 (now):** plugins run in-process. Built-in plugins are registered by the catalog in `api/providers/registry.py`; third-party packages add plugins through Python entry points (group `agent_harness.plugins.<kind>`, for example `agent_harness.plugins.model`). Duplicate names fail at startup.
- **Stage 2 (later, optional):** a separate plugin runtime process for installing plugins at runtime or isolating untrusted plugins. The port contracts must not change when this happens, so keep them serializable: plain records in, plain records or streams of records out.

## Credentials

- Credentials are stored per workspace, encrypted in the database with the master key, and shown masked in the Admin UI.
- Encryption is AES-256-GCM with a key derived from the master key for this purpose only. Ciphertext is versioned (`v1:`) so another key provider can be added later, and the workspace and provider are authenticated with it, so a value copied to another row does not decrypt.
- The Admin UI sends a masked secret back unchanged to keep the stored value; the server never returns a secret in clear.
- A connection check makes one minimal real request (a few output tokens) with the given or stored values and reports one of the error categories above.
- Only the composition root decrypts them, right before constructing the plugin instance.
- Never log credentials, include them in traces, or return them from any API.

## Policies around plugins

Plugins implement capabilities; they do not own policy. Permissions, approval rules, rate limits, timeouts, fallback order, and which moderation checks run where are admin configuration enforced by application services, never by individual plugins.

## Tools

- Native tool plugins and MCP tools are adapted into one Tool Registry with a common tool definition.
- A native tool plugin's manifest has one credential form for the plugin and, per tool, the arguments the model fills (`parameters`, a JSON schema) and the settings the admin fills when attaching the tool to an app (`settings_schema`). The model never sees the settings. Built-ins live in `api/providers/tool/`; third-party plugins use the entry-point group `agent_harness.plugins.tool`, and tool names must be unique across all plugins.
- A tool's description for a run comes from `ToolPlugin.model_description(tool, context)`, asked once when the run's tools are built. `NativeToolPlugin` returns the manifest's `model_description`; a plugin overrides it only to adapt the text to the run's caller (the knowledge tool lists the bases the caller may read), and it must name nothing the caller may not reach. The registry's `ToolDefinition` keeps the manifest's text.
- A tool never raises for an expected failure: it returns a stable error code (`invalid_arguments`, `credentials_missing`, `host_not_allowed`, `blocked_address`, …) and a short message for the model.
- Admins also define tools without code (spec P3-04): OpenAPI imports (`<identifier>__<operationId>`) and HTTP tools (`http__<name>`, stored as one-operation imports). One reader (`adapters/openapi`) and one caller (`providers/tool/openapi_caller.py`) serve both; the Tool Registry resolves a name that is not a native tool through them. Apps offered as tools (`app__<name>`) run the called app's whole chat run in the calling worker, on a hidden `app_tool` deployment of that app.
- Protocols other than HTTP (SMTP) connect through `OutboundSockets.open_socket`, which checks the address like the HTTP clients and only reaches the operator's allowed socket ports.
- MCP servers connect over HTTP only (stdio is deferred). The admin approves each server; the harness pins a hash of each tool description at approval time and blocks the tool when the description changes until re-approved.
- Every call of a run goes through the ledger (`services/tool_calls`), which records it before the tool runs, so a call is made at most once even when a worker dies or a task is delivered twice. `ToolCall.idempotency_key` (`<run id>:<call id>`) is the same each time: pass it on when the service accepts one. `send_email` derives its `Message-ID` from it, and an API that declares an `Idempotency-Key` header gets it without the model seeing the parameter.
- MCP tool annotations (`readOnlyHint`, `destructiveHint`) are untrusted hints. They may seed suggested defaults in the Admin UI but never decide approval.
- Tool results are untrusted input: validate them at the boundary and pass them through moderation when the admin enables it.
