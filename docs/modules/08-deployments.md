# 8. Deployments

## What it does

A **deployment** is one way for people to reach an agent. One agent can have several, each with its own access rules and limits.

| Kind | For whom |
|---|---|
| Widget | Visitors of a website, embedded with a script tag |
| Standalone page | People with a link: public, or private for workspace accounts |
| API (`/v1`) | Servers, with an API key; answers as JSON or as a stream |
| Channel | Telegram and Discord; see [Messaging channels](09-messaging-channels.md) |

**Main features**

- Visitors can be anonymous, or signed in through a token from the website's own server.
- Conversation history that people can reopen and delete.
- Colors, texts, and starter questions per deployment.
- Ready-to-copy code, a prompt for AI coding assistants, and an inspector that explains why a token is refused.
- Limits per user, deployment, API key, and IP address.

**Not supported yet:** server SDKs, and single sign-on for standalone pages.

## Technology and techniques

| Need | What we use | Why |
|---|---|---|
| Embedding | A cross-origin iframe added by a small script | The host page cannot read the chat, and its styles do not leak in |
| Allowed sites | `frame-ancestors` and an origin check on every message | The widget does not render on other sites |
| Page and widget | `postMessage` with an exact target and allowed types only | A message never goes to an unknown page |
| Who the visitor is | A short-lived JWT signed with ES256 by the host's server | Nothing typed in the chat can change an identity |
| Signing keys | Created in the browser with Web Crypto; only the public key is saved | The server never holds the private key |
| Keys published by the host (JWKS URL) | Fetched through the guarded outbound client, over https, with at most 256 KB and 5 seconds, and 10 sign-ins waiting at once | An address typed by an admin cannot reach internal services or hold the API's threads |
| Key rotation | Several active keys, chosen by `kid` | Keys change without downtime |
| API keys | Shown once, stored as a SHA-256 hash | A database dump holds no usable key |
| Waiting for an answer | Async waiting on Redis, up to 120 seconds by default | A waiting request does not hold a thread |
| Rate limits | A sliding window in Redis, checked by one Lua script | A refused request uses no quota |

Suggested limits: 20 messages per minute per user, 300 per deployment, 60 per API key, 20 answers at once, and 30 new sessions per minute per IP address.

## Where the code is

`api/services/{deployments,widget,api_keys,rate_limits}/`, `api/controllers/{widget,v1}/`, `api/adapters/auth/host_tokens.py`, `web/public/embed.js`, `web/src/features/{deployments,chat-widget,standalone-chat}/`. Contract: [widget embedding](../../docs/WIDGET_EMBED.md). User guides: [deployments](../../guide/04-deployments.md), [website widget](../../guide/05-website-widget.md), [server API](../../guide/07-server-api.md).

## Before you change it

### Must stay true

| Rule | Where it lives |
|---|---|
| Identity comes only from a verified token or key, never from chat input | `services/widget/admission.py`, `services/api_keys/service.py` |
| Only ES256 is accepted, whatever the token says | `adapters/auth/host_tokens.py` |
| The private signing key never reaches the server | `key-pair.ts` in the web app |
| End users belong to one deployment and are never merged across them | `end_users` table |
| Every failed API key gives the same error | `services/api_keys/service.py` |
| A widget page can be framed only by its allowed origins | `web/src/proxy.ts` |
| Messages between page and widget name an exact target | `web/public/embed.js`, `host-messages.ts` |
| A refused request uses no rate limit | `adapters/rate_limits/redis_sliding_window.py` |

### What changes together

| When you | Also change |
|---|---|
| Change `embed.js` | The widget's constants; `embed-contract.test.ts` compares them. Sites already load the old file, so keep old options working |
| Add a kind of deployment | `DeploymentKind`, admission, limits, readiness, the deployment page, and the deletion check |
| Add a `/v1` field | The guide. Other people's servers depend on it, so add fields and never rename them |
| Add a rate limit | `services/rate_limits/`, `EffectiveRateLimits`, and the ceilings of the system admin |
| Change the blocking timeout | It must stay below the proxy limit in `web/next.config.ts` |

### Tests to run

```bash
# in api/
uv run pytest tests/unit/services/deployments tests/unit/services/widget tests/unit/services/api_keys tests/unit/services/rate_limits
uv run pytest tests/unit/adapters/test_host_and_widget_tokens.py tests/unit/adapters/test_jwks_fetching.py tests/unit/adapters/test_signing_keys.py
uv run pytest tests/integration/acceptance/test_p2_acceptance.py tests/integration/controllers/test_v1_api.py   # needs Docker

# in web/
pnpm vitest run src/features/deployments src/features/chat-widget src/proxy.test.ts
```

`test_p2_acceptance.py` serves one agent through every surface at once. Run it after any change to admission.

### Already considered

| Idea | Decision |
|---|---|
| Shadow DOM instead of an iframe | Refused. Scripts of the page could read the chat |
| A shared password for a chat page | Refused. Private pages use accounts |
| A widget created with every agent | Removed. An admin adds a deployment when it is needed |
| Cookies inside the widget | Refused. Browsers block them in a cross-site iframe |
| Refusing every request when Redis is down | Refused. Limits protect capacity, so requests are allowed and a warning is logged |

## Sources

| Source | What we took |
|---|---|
| [RFC 8725](https://datatracker.ietf.org/doc/html/rfc8725) | Accepting only one signing algorithm |
| [RFC 7638](https://datatracker.ietf.org/doc/html/rfc7638) | Recognizing a key that was added twice |
| [MDN: exporting keys](https://developer.mozilla.org/en-US/docs/Web/API/SubtleCrypto/exportKey) | Creating key pairs in the browser |
| [CSP Level 3](https://www.w3.org/TR/CSP3/) | `frame-ancestors` |
| Zendesk Messaging and Intercom | Signing keys with an id, and checking a token before enforcing it |
| An established open-source LLM app platform (read in its source) | Blocking and streaming answers, a limit on simultaneous answers |

**Our own choices:** several deployments of each kind per agent, and users kept apart per deployment.
