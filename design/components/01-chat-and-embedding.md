# 1. Chat, models, and embedding

**Status:** decided. Deferred: server SDK for host projects (Python and Node).

## Decisions

- **Embedding:** a script loader injects a cross-origin iframe. The widget and the host page talk only through `postMessage`: check `event.origin` against an allowlist on every message, always send with an explicit `targetOrigin`, and accept only allowlisted message types. Theme values pass into the iframe as configuration and become CSS variables. Widget theming beyond CSS variables is deferred.
- **End-user identity:** the host backend signs a short-lived JWT with ES256; the harness verifies it against the host's JWKS (`kid` for key rotation), pins the algorithm, and never trusts the `alg` header. The harness never holds the host's signing key.
- **Anonymous users:** supported for landing pages. They use a public site key plus an origin check and map to the anonymous role, whose permissions and rate limits the admin configures (see component 5).
- **Streaming:** Server-Sent Events with a periodic `ping` heartbeat. Chat runs publish events to Redis Streams; the SSE endpoint relays them, which also lets a client reconnect.
- **Models:** each provider is a model plugin built on the provider's official SDK or on Pydantic AI's provider (see component 9). No LiteLLM.
- **API framework:** FastAPI (ASGI with native SSE support).
- **Admin UI:** a separate `web` container (Next.js).
- **Configuration:** environment variables hold the master key and infrastructure connections only; the database is the source of truth; configuration exports and imports as versioned YAML. Provider API keys are encrypted in the database and shown masked, with a "test connection" action.
- **Database:** PostgreSQL with pgvector by default; the vector store is selectable.

## Research notes

- **Iframe over Shadow DOM.** Shadow DOM isolates CSS only; host-page scripts can still read the DOM, tokens, and chat content. Established chat widgets inject a cross-origin iframe through a loader script and expose a small JS API on the host page. Lesson from public vulnerability reports in chat embeds: a wildcard `targetOrigin` leaks messages, so the origin check must exist from day one.
- **Host-signed JWT.** Identity verification in chat products moved from HMAC hashes to JWTs for expiry and rotation. OWASP recommends ES256, PS256, or EdDSA and advises against RS256; ES256 has the widest library support. RFC 8725 requires the verifier to pin the algorithm.
- **SSE.** The major LLM SDKs stream over SSE. Reconnection does not resume an LLM stream by itself, so the server must keep the event position. Proxies must not buffer, and a heartbeat keeps idle connections open while tools run.
- **FastAPI over Flask.** Flask's documentation says async views still occupy one worker per request and points to Quart for many long-lived connections. FastAPI runs on ASGI and has native SSE (`EventSourceResponse`, since 0.135.0).
- **Thin model adapters over LiteLLM.** Fewer dependencies and full control of provider features such as prompt caching; LiteLLM also had a supply-chain incident in its build pipeline in March 2026.

## Sources

- https://developers.chatwoot.com/self-hosted/restricted-instances
- https://botpress.com/docs/web-chat-iframe
- https://developer.salesforce.com/blogs/2020/02/use-an-iframe-to-protect-embedded-service-chat-on-your-website
- https://dev.to/michael-yousrie/things-shadow-dom-does-not-isolate-3jj3
- https://developers.intercom.com/installing-intercom/web/identity-verification
- https://cheatsheetseries.owasp.org/cheatsheets/JSON_Web_Token_Cheat_Sheet.html
- https://datatracker.ietf.org/doc/html/rfc8725
- https://ably.com/blog/websockets-vs-http-for-ai-streaming-and-agents
- https://flask.palletsprojects.com/async-await
- https://fastapi.tiangolo.com/tutorial/server-sent-events/
- https://vercel.com/i/litellm-alternatives
