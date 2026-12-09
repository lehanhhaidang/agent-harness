# P3-03: MCP servers

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Let an admin connect MCP servers over Streamable HTTP, review and approve their tools, and keep approved tools pinned: a tool whose name, description, or schema changes is blocked until approved again. ([P3 step 3](../phases/P3.md#3-mcp-servers)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; check the current Pydantic AI and MCP documentation before writing the full spec.

- `POST /console/api/mcp-servers` with name, URL, headers (encrypted), timeout: the server is contacted once through the guarded client, its tools listed and stored with a hash each; status `pending_approval`.
- `POST /console/api/mcp-servers/{id}/approve` with the tool names to enable: those tools become available to attach to apps.
- Refresh (manual, and before each run at most every N minutes): a tool whose hash changed becomes `changed` and is not offered to the model; the admin sees the old and new description to re-approve.
- Server unreachable during a run: its tools fail with `tool_unavailable`; the answer continues without them.
- An MCP server URL on a blocked address: `422 blocked_address`.
- MCP annotations (`readOnlyHint`, `destructiveHint`) only prefill the approval policy suggestion.
- OAuth 2.1: on **Connect with OAuth**, discover the protected resource metadata (RFC 9728) and the authorization server metadata (RFC 8414), register a client (RFC 7591) unless the admin enters a client id and secret, open the authorization URL with PKCE and a state kept in Redis for 10 minutes, receive `GET /console/api/mcp-servers/oauth/callback`, exchange and store tokens encrypted; refresh before expiry; on refresh failure the server's status becomes `needs_auth`.
- Client credentials grant for servers that support it (no browser step).

## 3. Access and limits

- Owners and admins configure; end users act only through their role's policy. Limits follow the phase plan's suggested defaults, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None on authentication: headers and OAuth 2.1 both in this phase (settled 2026-12-09). Check before coding: the current MCP authorization spec revision, and whether FastMCP's client OAuth can be reused with our guarded HTTP client instead of writing the flow.
- Add `pydantic-ai-slim[mcp]` (FastMCP) as a dependency: check its transitive dependencies and size first.
