# 4. Tools, agent, and evaluation

**Status:** decided. Deferred: exposing the harness as an MCP server, custom tools imported from OpenAPI specs, MCP over stdio.

## Decisions

- **Two tool sources, one Tool Registry:**
  - **Native tool plugins:** Python plugins that declare their credentials in a manifest, so the Admin UI renders the key form or OAuth button; the harness handles token refresh.
  - **MCP servers over HTTP** (Streamable HTTP). The admin approves each server; the harness pins a hash of each tool description at approval time and blocks the tool when the description changes until re-approved. Stdio is deferred: it needs child processes inside the `api` container, which are hard to isolate.
  - The registry gives every tool one common definition, so policy, approval, and audit live in one place.
- **Policies per tool are admin configuration:** whether approval is needed (component 7), which roles may call it (component 5), rate limit, timeout. MCP annotations such as `readOnlyHint` or `destructiveHint` are untrusted hints that may seed defaults but never decide.
- **Agent runtime: Pydantic AI (V2).** It provides the tool-calling loop, deferred tools for approvals, MCP toolsets, usage limits, and event streaming. It stays behind the harness's own ports, so application code does not depend on it.
- **Evaluation:**
  - Selectable framework: Ragas or DeepEval, behind canonical metric names; a framework that lacks a metric skips it.
  - Metric groups: answer (faithfulness, answer relevancy, answer correctness, semantic similarity), retrieval (context precision, context recall, context relevance), agent (task completion, trajectory quality, tool selection and argument correctness, tool call accuracy).
  - Datasets come from a downloadable template uploaded as `.xlsx`; runs execute as Celery tasks with retry, cancel, and limits on rows and concurrent runs.
  - Includes the prompt version comparison promised in component 2.

## Research notes

- MCP alone is not enough for tools: someone must run each server, remote servers need OAuth 2.1, and annotations are explicitly untrusted when the server is untrusted. Native plugins cover common tools without running a server.
- Tool poisoning (instructions hidden in tool descriptions) and supply-chain changes after approval are the main MCP risks; pinning descriptions and per-server approval address them.
- In mainstream LLM platforms, built-in evaluation is often limited to paid editions. Shipping it in a self-hosted harness is a real gap to fill.

## Sources

- https://modelcontextprotocol.io
- https://blog.modelcontextprotocol.io/posts/2026-03-16-tool-annotations/
- https://techcommunity.microsoft.com/blog/microsoft-security-blog/the-state-of-mcp-security-in-2026/4531327
- https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/
- https://pydantic.dev/docs/ai/mcp/client/
- https://pydantic.dev/docs/ai/evals/evals/
