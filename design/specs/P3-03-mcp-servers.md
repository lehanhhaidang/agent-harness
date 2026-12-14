# P3-03: MCP servers

**Status:** approved by the owner (2026-12-09).

## 1. Goal

Let an admin connect MCP servers over Streamable HTTP, review and approve their tools, and keep approved tools pinned ([P3 step 3](../phases/P3.md#3-mcp-servers)). A tool whose definition changes after approval is blocked until it is approved again. Approved MCP tools join the Tool Registry from P3-02 with `source: mcp`. Attaching them to apps comes in step 6.

## 2. Behavior

Sources:
- **MCP specification, revision `2026-07-28`** (authorization pages read 2026-12-09):
  - Servers publish Protected Resource Metadata (RFC 9728). Clients take `resource_metadata` from the 401 `WWW-Authenticate` challenge, else try `/.well-known/oauth-protected-resource/<path>`, then the root.
  - Authorization server metadata: try RFC 8414, then OpenID Connect discovery, in the order the spec lists. The `issuer` in the document must match exactly, or the metadata is not used.
  - Client registration, in this priority order:
    1. a pre-registered client;
    2. Client ID Metadata Documents (CIMD), when the authorization server advertises `client_id_metadata_document_supported`;
    3. Dynamic Client Registration (RFC 7591), which is deprecated in this revision and kept for backward compatibility;
    4. asking the user.
  - CIMD: the client's `client_id` is an HTTPS URL with a path that serves a JSON document (`client_id`, `client_name`, `redirect_uris`), which the authorization server fetches.
  - Resource Indicators (RFC 8707) are required: the `resource` parameter, the server's canonical URI, goes in both the authorization and the token request.
  - The client checks the `iss` returned on the callback (RFC 9207).
  - Scopes: take the challenge's `scope`, else `scopes_supported`. On `403 insufficient_scope`, request the union of the scopes and authorize again, with a retry limit.
  - Tokens go only in `Authorization: Bearer`, never in a query string. Refresh tokens are not guaranteed. The client never sends the MCP server a token issued by anyone other than its authorization server.
  - Client credentials (server to server) is not in the core spec, only mentioned for step-up; it lives in the optional auth extensions.
- **The reference platform** (read in its source):
  - One row per workspace and server: name, a short server identifier, the URL encrypted with a hash for uniqueness, encrypted headers, encrypted OAuth credentials, an `authed` flag, a cached tool list, a timeout of 30 s, and an SSE read timeout of 300 s.
  - Its OAuth flow follows the same discovery order, with PKCE and a state kept in Redis that is deleted on first use. When a token refresh fails, it clears the credentials.
  - It has no tool approval or pinning. That part is ours (component 4).
- **Tool poisoning and "rug pulls"** (OWASP MCP03:2025; MITRE ATLAS AML.T0109 and AML.T0110; community write-ups):
  - The protocol has no integrity check. `notifications/tools/list_changed` is optional.
  - The common defense is to hash each tool's full definition at approval and block a tool whose hash changes until someone approves it again.
  - Hashing cannot catch a server that changes behaviour without changing its definition, or a tool that was poisoned from the start. That is why each server needs the admin's review.
- **Other clients** (read 2026-12-09):
  - Claude connectors use a client metadata document hosted by Anthropic when the server advertises it, fall back to Dynamic Client Registration otherwise, and let the user enter a client id ([remote MCP](https://www.claude.com/docs/connectors/custom/remote-mcp), [authentication](https://www.claude.com/docs/connectors/building/authentication)).
  - VS Code tries a configured client id, then a metadata document, then Dynamic Client Registration (as reported by [Zuplo's compatibility page](https://zuplo.com/learn/mcp/compatibility/clients/vs-code)).
  - Mainstream clients approve a server once. We found no documentation of them asking again when a tool's description changes. Hash pinning with blocking is what security tools do: [mcp-scan's tool pinning](https://explorer.invariantlabs.ai/docs/mcp-scan), [mcp-pin](https://pypi.org/project/mcp-pin/), and [RugSnare](https://mcpservers.org/servers/paraphern/rugsnare).
  - Prefixing tool names with the server is the common way to avoid collisions: LangChain (`{server}_{tool}`), the older LangChain.js adapter (`server__tool`), Agno (`tool_name_prefix`), Pydantic AI (`PrefixTools`), and Claude Code (`mcp__<server>__<tool>`).
- **Pydantic AI:** `MCPToolset` runs on the FastMCP client (`pydantic-ai-slim[mcp]`) and accepts an `http_client`, so calls go through our guarded client. It infers Streamable HTTP from the URL.

### Adding a server

1. **Add with headers or no auth**
   - *Input:* `POST /console/api/mcp-servers` with:
     - `name`;
     - `url` (https, or http only for a network the operator allowed);
     - `headers`: optional, for example an API key header;
     - `timeout_seconds`: default 30;
     - `auth`: `none`, `headers`, or `oauth`.
   - *Result:*
     - The URL and headers are stored encrypted, bound to the workspace and server. A hash of the normalized URL keeps one row per workspace and URL.
     - A short `identifier` is made from the name with the rule P3-04 uses (`domain/tools/naming.py`: `[a-z0-9_]`, accents dropped, at most 24 characters, never `__`). It prefixes every tool name.
     - It must be unique in the workspace across MCP servers and OpenAPI imports, which share the `<identifier>__<tool>` naming, and cannot be one of the reserved prefixes `http`, `app`, or `mcp` (`409 tool_name_taken`).
     - The server is contacted once through the guarded client: `initialize`, then `tools/list`.
     - Each tool is stored with its definition and a hash. The status is `pending` and nothing is offered to apps yet.
   - The response lists the server with `status: "pending_review"` and its tools.

2. **Review and approve tools**
   - *Input:* `POST /console/api/mcp-servers/{id}/approve` with the tool names to enable.
   - *Result:*
     - Those tools become `approved` and join the registry as `<identifier>__<tool>`, for example `crm__create_ticket` (owner, 2026-12-09).
     - Model APIs limit tool names (OpenAI: `[a-zA-Z0-9_-]`, at most 64 characters). A tool name with other characters has them replaced by `_`. A name that would be too long is cut and ends with 6 characters of its hash, so names stay unique.
     - Tools not listed become `disabled`, so the admin can enable them later.
     - The server's status becomes `active`. Approval records who approved and when.
   - What is hashed: the tool's `name`, `title`, `description`, `inputSchema`, and `outputSchema`, in canonical JSON (sorted keys, no whitespace), with SHA-256.
   - Annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) are not hashed. They are stored as hints and only seed the suggested policy in step 6.
   - The review screen (step 9) shows each tool's full description and schema, not a summary, because hidden instructions sit there.

3. **Refresh**
   - *Input:* `POST /console/api/mcp-servers/{id}/refresh`, or automatically at the start of a run (see 5).
   - *Result:* `tools/list` is compared with the stored tools:
     - same hash: no change;
     - different hash: the tool becomes `changed`. It is no longer offered, and the old and new definitions are kept for the admin to compare;
     - a new tool: `pending`;
     - a tool that disappeared: `removed`. Apps that attached it lose it, and step 9 shows that.
   - Approving a `changed` tool stores the new hash.

4. **Edit and delete**
   - `PATCH /console/api/mcp-servers/{id}` changes the name, headers, or timeout. Changing the URL sends every tool back to `pending`, because it may be another server.
   - `DELETE` removes the server, its tools, its tokens, and their attachments to apps.

### During a run

5. **Pinning is checked every run**
   - *Result:*
     - When a run includes tools from a server, the runner opens one MCP session for that server and calls `tools/list` once.
     - Only tools whose current hash equals the approved hash are given to the model.
     - A mismatch marks the tool `changed`, exactly as a refresh would, and logs a warning. The run continues without it.
     - Notifications such as `list_changed` are not trusted to report changes.
   - The cost is one `tools/list` per server per run, which `MCPToolset` makes anyway (owner, 2026-12-09). The trade-off: a harmless change, such as a fixed typo, also blocks the tool until an admin approves it again, which a periodic check would do too, only later.

6. **A server that cannot be reached**
   - *Result:* Its tools are left out of the run, the run continues, and the stored message notes `mcp_unavailable` for that server. A call that fails mid-run returns `tool_error` to the model, as P3-01 does for any failed tool.
   - After 3 failed runs in a row, the server's status becomes `unreachable`, which step 9 shows. The next success clears it.

7. **Results**
   - *Result:*
     - Text content is joined. Structured content is returned as JSON text.
     - Images and resources are replaced by a short placeholder (`[image omitted]`) in this phase.
     - `isError: true` becomes a failed call with `tool_error` and the server's text.
     - Everything is spotlighted and cut like other tool results.

### OAuth 2.1

8. **Connect with OAuth**
   - *Input:* `POST /console/api/mcp-servers/{id}/oauth/start` as an admin, for a server added with `auth: "oauth"`.
   - *Result:*
     - Discovery as the spec says: protected resource metadata, then authorization server metadata, with the issuer check. Every fetch goes through the guarded client.
     - Registration, in the spec's order, as Claude and VS Code do (owner, 2026-12-09):
       1. a client id (and secret) the admin entered;
       2. CIMD, when the server supports it and the operator has set `PUBLIC_URL` to an HTTPS address. Agent Harness then serves its client metadata document at `<public URL>/console/api/mcp/oauth/client-metadata.json`;
       3. Dynamic Client Registration;
       4. otherwise, ask the admin for a client id.
     - Agent Harness creates the PKCE (S256) verifier and a random `state`. It stores both in Redis for 10 minutes with the server id, the admin, the issuer, and the scopes, and returns the authorization URL. The Admin UI opens it.
     - The `resource` parameter is the server's canonical URL. Scopes come from the challenge or `scopes_supported`.

9. **Callback**
   - *Input:* `GET /console/api/mcp-servers/oauth/callback?code&state&iss`.
   - *Result:*
     - The state is read and deleted, so it works only once. The `iss` must match. The code is exchanged together with the verifier and `resource`.
     - The access and refresh tokens and their expiry are stored encrypted.
     - The server's tools are listed as in example 1, and the browser returns to the server's page in the Admin UI.
   - *Errors:* an unknown or expired state → the page shows "the sign-in expired, start again"; an issuer mismatch → `oauth_issuer_mismatch`; the authorization server returns an error → it is shown to the admin.

10. **Refresh and expiry**
    - *Result:*
      - Before a call, a token that expires within 60 s is refreshed. Concurrent runs are held off by a Redis lock per server, so only one refreshes.
      - When refresh fails, or there is no refresh token, the server's status becomes `needs_auth`. Its tools are left out of runs until an admin connects again. Stored tokens are kept until then, so a temporary outage does not lose them.
      - On `403 insufficient_scope`, the server becomes `needs_auth`, and the scope union is saved for the next connect. A run never opens a browser step.

11. **Client credentials** (server to server)
    - *Input:* A server added with `auth: "oauth"`, `grant: "client_credentials"`, and the client id and secret the admin enters.
    - *Result:* Tokens are fetched and refreshed with no browser step, using the same discovery and `resource` parameter. This follows the optional auth extension, not the core spec.

### Errors when adding or connecting

12. - A URL on an internal address, or a port that is not allowed → `422 blocked_address`.
    - The server does not answer MCP `initialize` → `422 mcp_handshake_failed`, with the server's error text.
    - A 401 without usable OAuth metadata for an `oauth` server → `422 oauth_discovery_failed`.
    - The same URL is already added in the workspace → `409 mcp_server_exists`.
    - Too many servers → `422 mcp_server_limit`.

### Implementation notes

- **Client library:** the official MCP SDK (`mcp`), the layer below FastMCP, instead of Pydantic AI's `MCPToolset`. Every tool here is a `RunTool` of our own registry, which does the pinning, spotlighting, cutting, and events; `MCPToolset` attaches to the agent directly and would bypass it. The SDK takes our guarded HTTP client and brings the discovery helpers of the MCP specification. It also avoids about a dozen extra packages.
- **Approving names the definition:** `approve` takes each tool's name and the hash of the definition the admin saw. If the server changed it in the meantime, the answer is `409 mcp_tool_changed`, so nobody approves a text they did not read.
- **A `changed` tool stays blocked** even if the server sends the approved definition again. A `removed` tool that returns with exactly the approved definition is approved again.
- **Editing:**
  - The identifier, and so every tool name, stays the same when the name changes.
  - Changing the URL drops approvals and tokens, and stored header values and secrets must be entered again, so they are never sent to a new address.
- **Addresses:** every URL the server names during discovery (metadata, registration, token) follows the same rule as the server's own: https, or http only in a network the operator allowed. Redirects are not followed.
- **PKCE:** an authorization server that does not advertise S256 is refused, as the MCP specification requires.
- **A token the server rejects (401)** is renewed once; a second rejection makes the server `needs_auth`.
- **Unreachable servers** are still tried by each run, so the next success clears the status without an admin.
- **`mcp_unavailable`:** opening a run returns the identifiers of the servers left out. Step 6, which gives runs their tools, stores them on the message.
- **Limits are operator settings**, as decided on 2026-12-10: `MCP_MAX_SERVERS_PER_WORKSPACE`, `MCP_MAX_TOOLS_PER_SERVER`, `MCP_TIMEOUT_SECONDS`, `MCP_MAX_TIMEOUT_SECONDS` (300), `MCP_FAILED_RUNS_BEFORE_UNREACHABLE`, and `MCP_MAX_RESPONSE_BYTES` (10 MB per response).
- **More error codes:** `mcp_server_not_found` (404), `mcp_needs_auth` (409), `invalid_mcp_server`, `oauth_failed`, `oauth_client_id_needed`, and `public_url_not_set`.
- **After signing in** the browser returns to `<PUBLIC_URL>/tools/mcp/<id>`, a page step 9 builds.

## 3. Access and limits

- Only owners and admins add, approve, connect, refresh, and delete servers. End users reach MCP tools only through an app's policy (step 6).
- One OAuth connection per server, made by an admin and shared by every app in the workspace. Per-end-user connections are not in this step.
- Suggested defaults, admin-configurable under operator ceilings:
  - 20 servers per workspace;
  - 100 tools listed per server; more fail the listing with `mcp_too_many_tools`;
  - 30 s timeout per call;
  - 3 failed runs before `unreachable`.
- Outbound calls follow the operator's `OutboundPolicy`.

## 4. Not in this step

- MCP over stdio, and SSE-only servers: Streamable HTTP only, as component 4 decided.
- Per-end-user OAuth (each user connecting their own account).
- MCP resources, prompts, sampling, and elicitation. Images in results.
- Attaching MCP tools to apps and policy (step 6); Admin UI pages (step 9).
- Agent Harness as an MCP server (P4).

## 5. Open questions

- None (settled with the owner, 2026-12-09):
  - Client registration order: a client id the admin enters, then CIMD, then Dynamic Client Registration.
  - `PUBLIC_URL`: an operator setting in `docker/.env.example` (the address where the operator runs Agent Harness), never taken from the Host header. It is used for the OAuth redirect and the CIMD document.
  - Pinning is checked at the start of every run that uses the server, plus a manual refresh.
  - Tool names are `<identifier>__<tool>`.
- To update when this spec is committed: the phase plan's "MCP authentication" row (registration order, CIMD, `resource` parameter) and the decision log.
