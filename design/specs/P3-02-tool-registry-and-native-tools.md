# P3-02: Tool Registry and native tools

**Status:** approved by the owner (2026-12-09).

## 1. Goal

Add one Tool Registry that describes every tool the same way, a manifest for native tool plugins, encrypted tool credentials per workspace, and the first native tools ([P3 step 2](../phases/P3.md#2-tool-registry-and-native-tools)). Tools become runnable `RunTool`s for the agent runtime from P3-01. No app uses them yet: attaching tools to apps and per-role policy come in step 6.

## 2. Behavior

Sources:
- **The reference platform's built-in tools** (read in its source):
  - Tools are grouped under a provider (`time`, `webscraper`, `code`, `audio`). The provider holds one credential form; each tool declares its parameters.
  - Each parameter is either filled by the model (`form: llm`) or set by the admin when the tool is attached to an app (`form: form`). For example, `current_time`'s time zone can be fixed by the admin.
  - Each tool has two descriptions: one for people and one for the model.
  - Credentials are stored per workspace and provider, encrypted (`tool_builtin_providers`). It also allows several named credentials per provider with a default; we leave that out.
  - Its web reader extracts a page's main text with `readabilipy`.
- **Our plugin contract** (`docs/BACKEND_PLUGINS.md`):
  - A plugin has a manifest with credential and parameter schemas. The Admin UI renders forms from them.
  - A plugin receives decrypted credentials and never reads settings or the database.
  - A plugin calls out through the guarded client it is handed.
  - Third-party plugins come through entry points.
- **Provider documentation** (read 2026-12-09):
  - [Tavily](https://docs.tavily.com/documentation/api-reference/endpoint/search): `POST https://api.tavily.com/search`, key required, about 20 requests per minute on the free plan.
  - [Brave Search](https://api-dashboard.search.brave.com/app/documentation/web-search): `GET https://api.search.brave.com/res/v1/web/search`, key in `X-Subscription-Token`.
  - [SearXNG](https://docs.searxng.org/dev/search_api.html): `GET <instance>/search?q=…&format=json`. JSON output must be enabled in the instance's `settings.yml`, otherwise the instance answers 403.
  - [Wikimedia](https://www.mediawiki.org/wiki/Wikimedia_APIs/Access_policy): a descriptive `User-Agent` is required, and requests with a generic one may be blocked.
- **Libraries:** [trafilatura](https://github.com/adbar/trafilatura) extracts a page's main text and is Apache-2.0 since 1.8. `ssrfguard`, already used for our guarded clients, also exposes `resolve` and `connect` for raw sockets, which SMTP can use.

### Registry and manifest

1. **A tool plugin's manifest**
   - *Result:* A tool plugin declares:
     - `name` and `label`, and `description` for people;
     - `credential_schema`: form fields, the same `FormField` type as model providers;
     - `tools`: a list of tool definitions. Each has:
       - `name`, unique across all plugins;
       - `label`, and `description` for people;
       - `model_description`: what the model reads;
       - `parameters`: a JSON schema of the arguments the model fills;
       - `settings_schema`: form fields the admin fills, which the model never sees or changes;
       - `hints`: `read_only` and `destructive`. Like MCP annotations, these only seed suggested defaults in step 6. They never decide approval.
   - Built-in plugins are listed in `providers/registry.py`. Third-party plugins use the entry-point group `agent_harness.plugins.tool`. A duplicate plugin or tool name fails at startup, as for model plugins.

2. **One definition for every source**
   - *Result:*
     - The registry returns `ToolDefinition` records with `name`, `description`, `parameters`, `source` (`native` now; `mcp`, `openapi`, `http`, and `app` in steps 3 and 4), and `hints`.
     - `registry.build(workspace_id, tool_name, settings, context)` returns a `RunTool` for P3-01's runtime. It decrypts the plugin's credentials only at that point, in the composition root.
     - `context` carries the workspace and app, the caller's role ids (the same verified `Requester` as retrieval), and the run and call ids. The call ids make up the idempotency key.

3. **Tool results**
   - *Result:* A tool returns a `ToolOutcome` (P3-01).
     - The runtime wraps a successful text in `<tool_result>` boundaries and cuts it to `TOOL_RESULT_MAX_CHARS`, as P3-01 already does.
     - A tool also caps what it downloads before converting it to text: 2 MB for `http_request` and `fetch_page`. A larger body is cut and the result says so. The cap is the operator setting `TOOL_DOWNLOAD_MAX_BYTES`.

### Admin API

4. **List tool plugins**
   - *Input:* `GET /console/api/tools` as an owner or admin.
   - *Result:* Each plugin with:
     - its manifest fields;
     - its tools' `name`, `label`, `description`, `parameters`, `settings_schema`, and `hints`;
     - `configured`: whether the workspace saved credentials. Plugins with no credential form always count as configured.

5. **Save, read, delete, and check credentials**
   - *Input:* The same calls as model providers, at `/console/api/tools/{plugin}/credentials` (`GET`, `PUT`, `DELETE`) and `/console/api/tools/{plugin}/check` (`POST`).
   - *Result:*
     - Values are encrypted bound to the workspace and plugin. A new `tool_credentials` table has one row per workspace and plugin.
     - Secrets come back masked. Sending back the masked value keeps the stored one.
     - The check makes one minimal real call: a one-result search for the search engines, and an SMTP connect and login with no message for email. It reports the same error kinds as providers (`authentication`, `rate_limited`, `unavailable`, `invalid_request`).
   - *Errors:* unknown plugin → `404 tool_plugin_not_found`; missing or invalid values → `422 invalid_credentials_input` (the same code as model providers; `invalid_credentials` is the sign-in error); no saved credentials → `404 credentials_not_configured`.

### Native tools

Arguments the model fills are in `parameters`. Values the admin fills are in `settings`. They are set per app when the tool is attached (owner, 2026-12-09, as the reference platform does), so each app can allow different hosts or email domains. Step 6 stores them; in this step tests pass them directly.

6. **Time** (plugin `time`, no credentials)
   - `current_time(timezone?)` returns the ISO 8601 time and the weekday. Setting: default time zone, `UTC` unless set.
   - `convert_timezone(datetime, from_timezone, to_timezone)`.
   - `weekday(date)`.
   - `timestamp_to_local(timestamp, timezone)` and `local_to_timestamp(datetime, timezone)`.
   - Time zones are IANA names. An unknown name fails with `invalid_arguments`. The `tzdata` package is added so lookups do not depend on the host.

7. **Web** (plugin `web`, no credentials)
   - `fetch_page(url)`:
     - fetches through the guarded client and returns the page's title and main text (trafilatura; owner, 2026-12-09) for HTML;
     - returns plain text and JSON as they are;
     - refuses any other content type with `unsupported_content`.
   - `http_request(method, url, query?, body?)`:
     - only `GET` and `POST`;
     - the URL's host must be in the setting `allowed_hosts`. An exact host or `*.example.com` (its subdomains, not `example.com` itself) is accepted; an empty list allows nothing. Redirects are followed only while every hop stays on an allowed host;
     - setting `headers` holds fixed headers (encrypted when marked secret) that the model cannot see;
     - returns the status code and the body as text.
   - *Errors:*
     - a host outside the list → `host_not_allowed`;
     - an internal address or a port that is not allowed → `blocked_address`;
     - a network error → `upstream_unavailable`;
     - a response of 400 or above is still a success with its status code, so the model can read the error.

8. **Web search** (three plugins: `tavily`, `brave_search`, `searxng`; owner, 2026-12-09, as Flowise and n8n list each engine as its own tool)
   - Each has one tool, `tavily_search`, `brave_search`, or `searxng_search`, with `query` and optional `max_results` (default 5, at most 10).
   - Each returns a numbered list of title, URL, and snippet.
   - Credentials:
     - Tavily and Brave: an API key;
     - SearXNG: the instance URL, with an optional key or header for instances behind auth.
   - Tavily and Brave call their fixed endpoints. SearXNG's admin-set URL goes through the guarded client. An instance on the operator's LAN must be in the operator's `allowed_networks`.
   - *Errors:* bad key → `upstream_authentication`; rate limit → `upstream_rate_limited`; SearXNG 403 → `upstream_invalid_request` with "enable the JSON format on the instance".

9. **Wikipedia** (plugin `wikipedia`, no credentials)
   - `wikipedia_search(query, language?)` returns up to 5 titles with snippets.
   - `wikipedia_read(title, language?)` returns the article's plain text from the MediaWiki Action API (`extracts`, plain text).
   - The language defaults to the setting `language` (`en` unless set). The tool accepts `en`, `vi`, `zh`, `ja`, and any other code Wikipedia serves.
   - Requests send `User-Agent: AgentHarness/<version> (+<project URL>)`, as Wikimedia's policy requires.

10. **Knowledge** (plugin `knowledge`, no credentials)
    - `search_knowledge(query)` searches the app's knowledge bases through `RetrievalService.retrieve_for_app`. It uses the caller's roles, so it finds exactly what chat retrieval would find for that caller and nothing more.
    - The result lists each chunk as a `<source>` block, numbered like the knowledge block.
    - The chunks it returns are also added to the message's sources, deduplicated, so citations work as for automatic retrieval (owner, 2026-12-09).
    - **The model is told what it can search** (owner, 2026-12-11):
      - When a run starts, the tool's description gets a list of the app's knowledge bases: each one's name and its existing description. For example: `Warranty: terms and duration per model`. A base without a description is listed by name.
      - The list holds only bases that one of the caller's roles may read, checked the same way as a search (`SearchIndex.can_read`). A base the caller may not read is not named, so the model cannot mention that it exists.
      - The order is the app's own. At most 20 bases are listed, and each description is cut at 200 characters; the text then says how many more there are. The tool still searches every base.
      - Each base takes one line: whitespace in its name and description is folded into single spaces, and a cut description ends with `…` (our own choice, 2026-12-11, so the model sees where the text stops).
      - With no readable base, the description stays the general one, and the tool behaves as before.
      - The argument stays `query` only, and there is still one tool for all bases. The Admin UI, the attachment, and the automatic retrieval before each answer do not change.
      - *Sources:* the reference platform offers one tool per knowledge base and uses the base's description, or its name, as the tool's description (read in its source, 2026-12-11). Keeping one tool with a list is our own choice: an app may have many bases, and models choose worse among many tools (P3-06 warns above 20). It is not measured yet.

11. **Math** (plugin `math`, no credentials)
    - `calculate(expression)` evaluates arithmetic with `+ - * / // % **`, parentheses, and the functions `sqrt, abs, round, min, max, floor, ceil, log, exp, sin, cos, tan` and `pi`, `e`.
    - It uses a safe evaluator library (`simpleeval`; owner, 2026-12-09), never `eval`.
    - Limits: exponents above 4,000 and inputs longer than 1,000 characters fail with `invalid_arguments`.

12. **Email** (plugin `email`)
    - Credentials: SMTP host, port, TLS mode (`starttls`, `ssl`, `none`), user, password (secret), from address, from name.
    - `send_email(to, subject, body)`: `to` is one or more addresses and the body is plain text.
    - Setting `allowed_recipient_domains`: when set, every recipient must be in those domains (`recipient_not_allowed`). Setting `max_recipients`: suggested default 5.
    - The SMTP host is resolved and connected through ssrfguard's `resolve` and `connect`, so it cannot reach internal addresses unless the operator allowed the network. Allowed SMTP ports are 25, 465, and 587.
    - *Errors:* login refused → `upstream_authentication`; a refused recipient → `recipient_rejected`.
    - The result names the accepted recipients and the message id. This tool is destructive by hint, so step 6 suggests approval for it.

### Errors common to every tool

13. **Failures stay inside the run**
    - *Result:* Every failure above is a `ToolOutcome.error(code)` with a short message for the model. P3-01 shows it as `tool_call_finished {status: "failed", error_code}`, and the run continues.
    - Missing credentials give `credentials_missing`; arguments that do not match the schema give `invalid_arguments`.
    - Secrets never appear in results, errors, or logs.

## 3. Access and limits

- Only owners and admins list tools and manage tool credentials. End users reach tools only through an app's policy (step 6).
- Suggested defaults, under operator ceilings:
  - download cap 2 MB (`TOOL_DOWNLOAD_MAX_BYTES`);
  - `max_results` at most 10;
  - email recipients at most 5;
  - the P3-01 timeouts and result size.
- Outbound calls follow the operator's `OutboundPolicy`, including allowed ports and networks.

## 4. Not in this step

- Attaching tools to apps, settings per app, allowed roles, approval, and rate limits (step 6).
- MCP (step 3); OpenAPI, HTTP tools, and apps as tools (step 4); the code sandbox (step 5).
- Several named credentials per plugin, and OAuth for tool plugins.
- HTML email and attachments; `fetch_page` for PDFs and other documents.
- Admin UI pages (step 9).
- A demo `refund` tool: left out until there is a real case (owner, 2026-12-09). P3's acceptance scenario uses `send_email` instead (owner, 2026-12-09).

## 5. Open questions

- None (settled with the owner, 2026-12-09).
