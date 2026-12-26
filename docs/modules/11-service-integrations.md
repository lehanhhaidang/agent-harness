# 11. Service integrations

## What it does

Workflow steps that work with one outside service, and the saved credentials they use. A credential is entered once, and a step stores only its id.

| Service | What it can do |
|---|---|
| Notion | Rows, pages, blocks, databases, users |
| Google Sheets | Read, add, update, and delete rows and sheets |
| Gmail | Messages, threads, drafts, labels; ask by mail and wait for the answer |
| X | Search, post, like, repost, direct messages |
| CoinGecko | Prices, markets, candles, history |
| QuickChart | Chart images from rows |
| Anything else | HTTP Request, with cURL import and ready-made requests |

**Kinds of credential:** bearer token, basic, one header, several headers, query parameter, OAuth2 client credentials, and OAuth2 sign-in in the browser.

**Tested so far:** CoinGecko and QuickChart were tried with the real services. Notion, X, Google Sheets, and Gmail have automated tests only.

## Technology and techniques

| Need | What we use | Why |
|---|---|---|
| New services | Operations and fields declared as data | The form, the checks, and the run read the same declaration |
| Secrets | Encrypted; only an id is in the workflow | History and exported files hold no secret |
| Where a secret may go | A list of allowed hosts, checked before every request | A changed address cannot steal a token |
| Changing the hosts | The secret must be entered again | Someone who can edit but does not know it cannot redirect it |
| Browser sign-in | OAuth2 authorization code with PKCE and a one-time state | The usual way to sign in to Google and X |
| Renewing tokens | One run at a time, behind a lock | Some services replace the refresh token at every use |
| Answers that repeat a secret | Replaced by `***` before anything is stored | Secrets do not reach the run history |
| Importing cURL | Read in the browser, never run | Secrets in the command are left out and named |
| Asking by mail | A signed link that works once | One click answers, and a mail scanner that only opens the link does not |
| Large numbers | Compared exactly, never as floating point | Post ids on X are too long for that |

## Where the code is

`api/services/workflows/integrations/`, `api/domain/workflows/{service_catalog,service_nodes}.py`, `api/services/http_credentials/`, `api/adapters/workflows/{http_auth,client_tokens,resource_http}.py`, `web/src/features/http-credentials/`. User guide: [connections](../../guide/14-connections.md).

## Before you change it

### Must stay true

| Rule | Where it lives |
|---|---|
| A workflow stores only a credential's id | `services/http_credentials/contracts.py` |
| The host is checked right before every request, each next page included | `adapters/workflows/resource_http.py` |
| Allowing another host, or changing the token address, needs the secret again | `services/http_credentials/service.py` |
| A request that carries a credential never follows a redirect | `resource_http.py` and `event_source.py` in `adapters/workflows/` |
| A secret repeated in an answer is replaced before anything is stored | `adapters/workflows/http_auth.py` |
| A write with an unclear result is not tried again | `_unknown_outcome` in `services/workflows/runs.py` |
| A browser sign-in belongs to the admin who started it and works once | `services/http_credentials/sign_in.py` |

### What changes together

**A new operation or service**

1. Declare it in `domain/workflows/service_catalog.py`. The form and the checks come from this.
2. Write what it does in `services/workflows/integrations/`, and register a new service in `__init__.py` there.
3. For a new service: `NodeType`, its icon, starter settings, and texts. See [Workflows](10-workflows.md).
4. Update the `services` part of `workflow_checks.json`; a test compares it with the catalog.

| When you | Also change |
|---|---|
| Add a kind of credential | `HttpCredentialKind`, `http_auth.py`, and the field list in `http-credentials-section.tsx` |
| Add an operation that writes | Say so in the catalog, so it is never repeated by accident |
| Add a ready-made request | Only the list in `presets.ts`. Call the address once before adding it |
| Rely on what a service answers | Read its current API reference; do not trust memory or older code |

### Tests to run

```bash
# in api/
uv run pytest tests/unit/services/http_credentials tests/unit/services/workflows tests/unit/domain/workflows/test_service_nodes.py tests/unit/adapters/workflows
uv run pytest tests/integration/controllers/test_http_credentials.py tests/integration/controllers/test_workflow_services.py   # needs Docker

# in web/
pnpm vitest run src/features/http-credentials src/features/workflows/service-settings.test.tsx src/features/workflows/curl.test.ts
```

### Already considered

| Idea | Decision |
|---|---|
| Allowing a credential on every host by default | Refused. The list of hosts is required |
| Secrets typed into a step | Refused. Such headers are blocked, and the form points to credentials |
| Events from CoinGecko | Not possible. The service removed them |
| Steps that control a browser | Not planned |
| Finding the last row and writing after it in Google Sheets | Refused. Two runs at once could overwrite each other |

## Sources

| Source | What we took |
|---|---|
| [n8n](https://docs.n8n.io/) (behavior only, no code) | The operations of each service, allowed domains, cURL import, asking by mail |
| [RFC 6749](https://datatracker.ietf.org/doc/html/rfc6749), [RFC 7636](https://datatracker.ietf.org/doc/html/rfc7636), [RFC 9700](https://datatracker.ietf.org/doc/html/rfc9700) | OAuth2, PKCE, and current security advice |
| [Notion API](https://developers.notion.com/reference) | Pages, databases, and Markdown |
| [Google Sheets API](https://developers.google.com/workspace/sheets/api/reference/rest), [Gmail API](https://developers.google.com/workspace/gmail/api/reference/rest) | Rows and mail |
| [X API](https://docs.x.com/x-api) | Posts and search |
| [CoinGecko API](https://docs.coingecko.com/v3.0.1/reference/endpoint-overview), [QuickChart](https://quickchart.io/documentation/) | Market data and charts |

**Our own choices:** the list of allowed hosts is required, and new rows are added to Google Sheets in one atomic request.
