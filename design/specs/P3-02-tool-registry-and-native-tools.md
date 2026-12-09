# P3-02: Tool Registry and native tools

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Add one Tool Registry that lists every tool with a common definition (name, description, JSON schema of arguments, source, risk hints), native tool plugins declared by a manifest, encrypted workspace tool credentials, and the first native tools. ([P3 step 2](../phases/P3.md#2-tool-registry-and-native-tools)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; check the current Pydantic AI and MCP documentation before writing the full spec.

- `GET /console/api/tools` lists native tools with their credential form and whether credentials are set.
- `PUT /console/api/tools/{plugin}/credentials` stores encrypted credentials (masked on read, like provider keys).
- `http_request`: method GET or POST, URL limited to the hosts the admin allows for this tool; goes through the guarded client; private addresses refused (`blocked_address`); response cut to a size limit.
- Time tools: `current_time`, `convert_timezone`, `weekday`, `timestamp_to_local`, `local_to_timestamp` (IANA time zones).
- `fetch_page`: reads a web page as text (main content), through the guarded client, size-limited.
- `web_search`: Tavily or Brave Search (each with its own API key), or SearXNG (self-hosted, the admin enters its URL); returns titles, URLs, snippets.
- `wikipedia`: searches and reads Wikipedia articles in a chosen language, no key.
- `search_knowledge`: searches the app's knowledge bases with the caller's roles (same filter as chat retrieval); results spotlighted like retrieved chunks.
- `calculate`: evaluates arithmetic expressions with a safe parser (no `eval`, no names besides math functions).
- `send_email`: sends through the SMTP server the admin configures (host, port, TLS, user, password encrypted, from address); recipients may be limited to allowed domains.
- `refund` (demo): records `{order_id, amount, reason}` in a demo table and returns a reference; accepts an idempotency key and returns the same reference on a repeat.
- Every tool result reaches the model wrapped in the spotlighting boundary used for knowledge, cut to `TOOL_RESULT_MAX_CHARS` (suggested 20,000).

## 3. Access and limits

- Owners and admins configure; end users act only through their role's policy. Limits follow the phase plan's suggested defaults, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None on the list (settled 2026-12-09). Check before coding: Tavily, Brave Search, SearXNG, and Wikipedia API terms and response shapes; which HTML-to-text library to reuse for `fetch_page`.
