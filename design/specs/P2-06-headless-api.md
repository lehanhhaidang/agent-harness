# P2-06: Headless API (`/v1`) and hashed API keys

## 1. Goal

Let a server, for example an n8n workflow relaying Telegram messages, chat with an app through an `api` deployment. It authenticates with an API key and gets the answer as JSON (`blocking`) or as the same event stream the widget uses (`streaming`). Each key either binds fixed app roles, or requires a verified user token from the host ([P2 step 6](../phases/P2.md#6-headless-api-v1-and-hashed-api-keys)).

## 2. Behavior

Sources:
- `blocking` and `streaming` response modes, `blocking` as the default, a `conversation_id` to continue a conversation, and list, read, delete, and stop endpoints for conversations and runs: the service API of established platforms.
- Keys shown once and stored as a SHA-256 hash with a short display prefix: our rule for tokens in [backend architecture](../../docs/BACKEND_ARCHITECTURE.md). Established platforms store raw API tokens.
- Two identity modes; `external_user_id` scoped per deployment, so rotating a key keeps history; the `blocking` timeout and its active-run accounting: settled in [P2](../phases/P2.md) (2026-12-05, 2026-12-06, and 2026-12-08).
- Settled with the owner on 2026-12-08: `conversation_id: "latest"`; model errors in `blocking` mode as HTTP error statuses; one per-key message limit per deployment.
- Waiting without holding a thread (examples 15 and 16):
  - [FastAPI, async](https://fastapi.tiangolo.com/async/): plain `def` path operations run in an external threadpool, and `async def` is recommended when the library supports `await`.
  - [AnyIO, threads](https://anyio.readthedocs.io/en/stable/threads.html): the default thread limiter is 40.
  - [redis-py asyncio](https://redis.readthedocs.io/en/stable/examples/asyncio_examples.html): `redis.asyncio` provides coroutine commands.
  - [FastAPI `StreamingResponse`](https://fastapi.tiangolo.com/advanced/custom-response/#streamingresponse): accepts an async generator.
  - The reference platform serves long-lived streams with gevent workers and caps them with gunicorn's `--worker-connections` (its `api/docker/entrypoint.sh`).
  - uvicorn's `--limit-concurrency` answers `503` above the limit (read in uvicorn 0.55.0's `protocols/http/h11_impl.py`; its docs site did not load).
- Client IP (example 17): uvicorn's `--proxy-headers` with `FORWARDED_ALLOW_IPS`, whose `ProxyHeadersMiddleware` takes the first untrusted address from the right of `X-Forwarded-For` (read in `uvicorn/middleware/proxy_headers.py`, which cites MDN's `X-Forwarded-For` page). It replaces the hop count P2-05 introduced.

### Normal path

1. **Creating an `api` deployment and a fixed-role key**
   - *Input:* Admin calls `PUT /console/api/apps/{app_id}/deployments/api` with `{ "enabled": true, "name": "n8n" }`, then `POST /console/api/deployments/{deployment_id}/api-keys` with `{ "name": "Telegram bot", "identity_mode": "fixed_roles", "role_ids": ["<R_guest>"] }`.
   - *Result:*
     - `PUT` creates (or updates) the app's primary `api` deployment and returns `DeploymentResponse`. `kind` is `"api"`, `code` is a 12-character string, and there is no `site_key` and no origins.
     - `POST` returns `201` with `{ "id", "name", "identity_mode", "role_ids", "key_prefix", "secret", "created_at", "last_used_at": null }`.
     - `secret` is `harness_sk_` followed by 43 URL-safe characters (32 random bytes). It appears only in this response; the database keeps `key_prefix` (the first 12 characters) and the SHA-256 hex digest.
     - `GET /console/api/deployments/{deployment_id}/api-keys` lists the keys without `secret`.

2. **Blocking chat as an external user**
   - *Input:* `POST /v1/chat/messages` with `Authorization: Bearer harness_sk_…` and `{ "query": "How many leave days do I get?", "external_user_id": "tg-123456", "conversation_id": "latest" }`. `response_mode` is omitted, which means `blocking`.
   - *Result:*
     - The end user is `(deployment_id, subject = "external:tg-123456")`, created on first sight. The caller is an `EndUserCaller` with the key's roles and the attribute `id = "tg-123456"`.
     - `"latest"` continues the end user's most recently updated conversation on this deployment, or starts a new one when there is none.
     - The run is queued to the worker as for the widget; the request waits on the run's event stream for its terminal event.
     - Returns `200` with `{ "run_id", "conversation_id", "status": "succeeded", "answer", "sources": [...], "usage": { "input_tokens", "output_tokens", … }, "latency_ms" }`. `sources` is empty when the app hides sources.

3. **Streaming chat**
   - *Input:* The same request with `"response_mode": "streaming"`.
   - *Result:* `200` `text/event-stream` with the same frames as `POST /widget/api/chat` (`run_started`, `retrieval`, `text_delta`, `message_end`, `error`, `stopped`, and `ping`). `GET /v1/runs/{run_id}/events` with `Last-Event-ID` resumes the stream, `GET /v1/runs/{run_id}` returns the run state, and `POST /v1/runs/{run_id}/stop` stops it (`202`).

4. **Conversations of an external user**
   - *Input:* `GET /v1/conversations?external_user_id=tg-123456&limit=20`, then `GET /v1/conversations/{id}/messages?external_user_id=tg-123456`, then `DELETE /v1/conversations/{id}?external_user_id=tg-123456`.
   - *Result:*
     - The same shapes as the widget endpoints of P2-04, newest activity first, `limit` from 1 to 100 (default 50).
     - They are scoped to `(workspace_id, app_id, deployment_id, end_user_id)`; `history_enabled = false` on the deployment returns `403` `history_disabled`.
     - Without `external_user_id`, a fixed-role key acts as one shared end user, `subject = "api-key:<key id>"`.

5. **Rotating a key keeps history**
   - *Input:* Admin creates key `K2` on the same deployment, revokes `K1` (`DELETE /console/api/deployments/{deployment_id}/api-keys/{K1.id}`, `204`), and the workflow switches to `K2` with the same `external_user_id`.
   - *Result:* `K1` fails with `401` on its next request, without waiting for a cache to expire. `K2` with `"latest"` continues the user's conversation, because the end user belongs to the deployment, not to the key.

6. **Verified user token mode**
   - *Input:*
     - Admin creates a key with `{ "identity_mode": "verified_user", "name": "Portal backend" }`; `role_ids` is not allowed.
     - The deployment has an ES256 signing key or a `jwks_url`, and a role mapping (P2-02 endpoints, which accept `api` deployments).
     - The host server sends `Authorization: Bearer harness_sk_…` and `X-Harness-User-Token: <host-signed ES256 JWT>`.
   - *Result:*
     - The user token is checked exactly as `POST /widget/api/session` checks host tokens: algorithm, `kid`, issuer, audience, and `exp`, with Direct or Explicit role matching.
     - The end user is `(deployment_id, subject = <sub>)`. Roles and the `name` and `email` attributes come from the token only.

7. **Usage and rate limits**
   - *Input:* Messages through `/v1`.
   - *Result:*
     - Runs are recorded in usage like widget runs.
     - The P2-05 limits apply, with the external user, or the shared key user, as the end user.
     - A new per-key limit applies to each key of the deployment: `messages_per_api_key_per_minute`, suggested 60, set through the same `rate-limits` endpoint, under the ceiling `RATE_LIMIT_CEILING_MESSAGES_PER_API_KEY_PER_MINUTE`.
     - A `blocking` request counts as an active run until its run ends, like any run.

### Edge cases and errors

8. **Missing, unknown, or revoked key, or a disabled deployment**
   - *Input:* No `Authorization` header, a key whose hash matches nothing, a revoked key, or a key of an `api` deployment with `enabled = false`.
   - *Result:* `401` `invalid_api_key`, with the same response in every case, so the response does not tell which of these happened. Keys are compared by hash; the secret is never logged.

9. **Identity mismatches**
   - *Input:*
     - A `fixed_roles` key sent with `X-Harness-User-Token`.
     - A `verified_user` key sent with `external_user_id`.
     - A `verified_user` key without a user token, or with an invalid one.
     - A valid token whose roles match nothing.
     - An `external_user_id` that is empty, over 128 characters, or contains control characters.
   - *Result:*
     - `422` `identity_mode_mismatch` for the first two.
     - `401` `invalid_user_token` for a missing or invalid token.
     - `403` `no_allowed_role` when no role matches.
     - `422` `invalid_external_user_id` for a bad `external_user_id`.

10. **Blocking timeout**
    - *Input:* The run does not end within `API_BLOCKING_TIMEOUT_SECONDS` (operator setting, default 120).
    - *Result:* `504` `blocking_timeout` with `{ "run_id", "conversation_id" }`. The run continues; the caller can read it later with `GET /v1/runs/{run_id}`.

11. **Model or configuration error in blocking mode**
    - *Input:* The run ends with an `error` event (for example `model_quota_exceeded` with status 503, or `not_configured`).
    - *Result:* the HTTP status of the `error` event, with `{ "code", "message", "run_id", "conversation_id" }`, so an n8n HTTP node takes its error branch. A run stopped through `/stop` returns `200` with `status: "stopped"` and the partial answer.

12. **Other callers' runs and conversations**
    - *Input:* A key of deployment `D1` asks for a run or conversation of deployment `D2`, or of another `external_user_id` on `D1`.
    - *Result:* `404` `run_not_found` or `conversation_not_found`, as in P2-04.

13. **Invalid key settings**
    - *Input:* A `fixed_roles` key with no `role_ids`, with a role of another app, or a name outside 1 to 128 characters; more than `API_MAX_KEYS_PER_DEPLOYMENT` (operator setting, default 10) keys on a deployment; key endpoints on a deployment that is not `api`.
    - *Result:*
      - `422` `invalid_api_key_settings`, `unknown_roles`, or `api_key_limit_reached` for the key settings and the key limit.
      - `422` `invalid_deployment_kind` for a deployment that is not `api`.

14. **Reaching `/v1` through the Admin UI origin**
    - *Input:* A workflow calls `https://chat.example/v1/chat/messages` on the web container, which forwards `/v1/` to the API like `/console/api/` and `/widget/api/`.
    - *Result:* Next.js cuts proxied requests at 30 seconds by default, which is shorter than the blocking timeout. The web container raises `experimental.proxyTimeout` above `API_BLOCKING_TIMEOUT_SECONDS` (default 150 seconds). `/v1` sends no CORS headers: keys are for servers, not browsers.

### Serving long waits and client addresses

15. **Waiting without holding a thread**
    - *Input:* 100 callers wait at once: `blocking` requests, `streaming` requests, and widget event streams.
    - *Result:*
      - The waits are `async`. `POST /v1/chat/messages`, the `/v1` and `/widget/api` event streams, and the blocking wait read Redis through `redis.asyncio`, so a waiting caller holds no thread.
      - Database work (admission, starting a run, reading a run) still runs in the threadpool through Starlette's `run_in_threadpool`, briefly.
      - Console pages and sign-in keep responding while those 100 callers wait.

16. **Server-wide connection ceiling**
    - *Input:* The operator sets `API_LIMIT_CONCURRENCY=500` in `docker/.env`.
    - *Result:* the API starts with `uvicorn --limit-concurrency 500`. Beyond 500 open connections or tasks, uvicorn answers `503` before the app runs. Unset (the default) means no ceiling, as in uvicorn.

17. **Client IP through trusted proxies (replaces `TRUSTED_PROXY_HOPS` from P2-05)**
    - *Input:* The browser reaches the API through the web container on the compose network.
    - *Result:*
      - The rate limiter uses `request.client.host`.
      - uvicorn sets it with `--proxy-headers`, trusting `X-Forwarded-For` only from addresses in `FORWARDED_ALLOW_IPS`.
      - The compose file gives its network a fixed subnet (`HARNESS_NETWORK_SUBNET`, default `172.30.0.0/24`) and sets `FORWARDED_ALLOW_IPS` to it, so the web container's forwarded client address counts and nothing else's does.
      - `TRUSTED_PROXY_HOPS` is removed.
      - What P2-05 says about forged headers without a reverse proxy in front still holds.

## 3. Access and limits

- **Console key and deployment endpoints:** `AdminCaller` (`owner` or `admin`) of the workspace; another workspace's IDs return `404`.
- **`/v1` endpoints:** a valid key of an enabled `api` deployment. Every query filters by `(workspace_id, app_id, deployment_id, end_user_id)`.
- **`last_used_at`:** updated at most once a minute per key, so each request does not write to the row.
- **Operator settings:** `API_BLOCKING_TIMEOUT_SECONDS` (default 120), `API_MAX_KEYS_PER_DEPLOYMENT` (default 10), `RATE_LIMIT_CEILING_MESSAGES_PER_API_KEY_PER_MINUTE` (unset means no ceiling), `API_LIMIT_CONCURRENCY` (unset means no ceiling), `FORWARDED_ALLOW_IPS` (uvicorn's own setting), and `HARNESS_NETWORK_SUBNET` (compose only).
- **Suggested defaults:** 60 messages per API key per minute; `external_user_id` up to 128 characters.

## 4. Not in this step

- Several `api` deployments per app from the console. The database allows them; this step's endpoint manages the primary one, and the full Deployments UI is step 8.
- Admin UI for API keys and code snippets (step 8).
- File attachments on `/v1` messages.
- Per-key rate limits that differ between keys of one deployment.
- Renaming conversations, feedback, and suggested questions.
- The n8n example workflow (step 9).

## 5. Open questions

None. The three choices above, and adding examples 15 to 17 to this step, were settled with the owner on 2026-12-08.
