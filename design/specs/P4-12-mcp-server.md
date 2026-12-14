# P4-12: Agent Harness as an MCP server

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Expose apps as MCP tools over Streamable HTTP, so other agents and automation tools (n8n, Claude, IDEs) can call them with Agent Harness's role-based access ([P4 step 12](../phases/P4.md#12-agent-harness-as-an-mcp-server)).

## 2. Behavior (outline)

Sources: the MCP specification (server side, Streamable HTTP); P2's `/v1` API keys and identity modes.

- An app's `api` deployment can also serve MCP at `/mcp/{deployment}`: `tools/list` returns one tool per exposed app (name, description, input `{question, conversation_id?}`), `tools/call` runs a chat turn and returns the answer and its sources as text.
- Authentication with P2 API keys (`Authorization: Bearer harness_sk_…`); `fixed_roles` and `verified_user` work as in `/v1`; the external user id comes from the key or a header.
- Rate limits and usage as for `/v1`; tool calls inside the app run with P3 policies, and approvals answer `input_required` as an MCP error the caller can show.

## 3. Access and limits

- Owners and admins choose which apps are exposed; callers need an API key of that deployment.

## 4. Not in this step

- MCP resources and prompts; OAuth for MCP clients (API keys first).

## 5. Open questions

- Which MCP server library to reuse (the official Python SDK or FastMCP) and how it mounts in FastAPI; check before the spec.
