# P2-05: Rate limits

## 1. Goal

Limit how fast chat requests and session starts reach an app, per end user, per deployment, and per IP, and cap how many answers a deployment generates at once, under two-tier limits (operator ceiling in the environment, admin value per deployment in the database) ([P2 step 5](../phases/P2.md#5-rate-limits)). Per-API-key limits use the same port and arrive with the API keys in step 6.

## 2. Behavior

Sources:
- Sliding-window counters in a Redis sorted set, checked and written in one Lua script, and a separate per-app cap on concurrent requests: established platforms use both (a request-rate limiter for public endpoints, and a per-app "max active requests" setting with an install-wide default).
- `429` with `Retry-After`: RFC 6585 §4 and RFC 9110 §10.2.3.
- Two-tier limits: our rule in [backend architecture](../../docs/BACKEND_ARCHITECTURE.md).
- Checking every scope in one script, so a refused request consumes no slot anywhere; failing open when Redis is down; trusting a set number of proxy hops for the client IP: our choices.

### Normal path

1. **Effective limits with suggested defaults**
   - *Input:* Operator ceilings unset. Deployment `D` has never saved rate limits. Admin calls `GET /console/api/deployments/{D}/rate-limits`.
   - *Result:* `200` with, per limit, the saved `value` (`null`), the operator `ceiling` (`null`), and the `effective` value: `messages_per_end_user_per_minute = 20`, `messages_per_deployment_per_minute = 300`, `max_active_runs = 20`, `session_starts_per_ip_per_minute = 30`.

2. **Saving limits within the ceiling**
   - *Input:* Operator sets `RATE_LIMIT_CEILING_MESSAGES_PER_END_USER_PER_MINUTE=60`. Admin calls `PUT /console/api/deployments/{D}/rate-limits` with `{ "messages_per_end_user_per_minute": 10, "messages_per_deployment_per_minute": 0, "max_active_runs": null, "session_starts_per_ip_per_minute": 50 }`.
   - *Result:* `200`.
     - `messages_per_end_user_per_minute` is effective at 10.
     - `0` means the deployment sets no limit of its own: `messages_per_deployment_per_minute` is effective at its ceiling, or unlimited when there is no ceiling.
     - `null` means the suggested default: `max_active_runs` is effective at 20.
     - A suggested default above the ceiling is lowered to the ceiling.

3. **Sending messages too fast as one end user**
   - *Input:* `D` allows 2 messages per end user per minute. A widget caller posts `POST /widget/api/chat` three times within 10 seconds.
   - *Result:*
     - The first two start runs as before.
     - The third returns `429` with code `rate_limited`, `Retry-After` set to the whole seconds until the oldest of the two leaves the 60-second window (at least 1), and no run, conversation, or message created.
     - Another end user on `D` is unaffected.

4. **A whole deployment busy**
   - *Input:* `D` allows 300 messages per minute and 20 active runs. 20 runs of `D` are `pending` or `running` when another end user posts a message.
   - *Result:* `429` with code `too_many_active_runs` and `Retry-After: 5`; the message is accepted again once a run ends. Runs older than 10 minutes that never ended (a crashed worker) no longer count, so a deployment cannot stay blocked forever.

5. **Starting sessions too fast from one IP**
   - *Input:* `D` allows 30 session starts per IP per minute. One IP calls `POST /widget/api/session/anonymous` (or `POST /widget/api/session`, or `POST /widget/api/standalone/{code}/session` for a standalone deployment) 31 times within a minute.
   - *Result:* the 31st returns `429` `rate_limited` with `Retry-After`. The counter is per IP and per deployment, so the same IP can still start sessions on another deployment.

6. **The widget and standalone page tell the user**
   - *Input:* `POST /widget/api/chat` returns `429`.
   - *Result:* the question stays in the composer and the chat shows a notice in the user's language (the widget's current locales, Vietnamese and English; Chinese and Japanese follow when the widget gains them): too many messages, try again in N seconds (`rate_limited`), or the assistant is busy, try again shortly (`too_many_active_runs`). Nothing is retried automatically.

### Edge cases and errors

7. **A refused request consumes nothing**
   - *Input:* `D` allows 2 messages per end user and 3 per deployment per minute. End user A sends 2, end user B sends 1 (the deployment is now full), then A sends a third.
   - *Result:* A's third message is refused. Neither A's counter nor the deployment's counter grows, because all of a request's scopes are checked and recorded in one Lua script, and only when every scope allows it. Time comes from `redis.call('TIME')`, so API replicas with skewed clocks agree.

8. **Value above the ceiling or invalid**
   - *Input:* With the ceiling at 60, admin saves `messages_per_end_user_per_minute = 100`, or any value below 0 or above 100 000.
   - *Result:* `422` with code `limit_above_ceiling` (above the ceiling) or `invalid_rate_limits` (out of range); nothing is saved.

9. **Redis unavailable**
   - *Input:* Redis does not answer while a message is posted.
   - *Result:* the request is allowed and a warning is logged. Rate limits protect capacity; refusing every chat because Redis is down would be worse than letting it through. The active-run cap still applies, because it counts runs in PostgreSQL.

10. **Client IP behind the Admin UI proxy** (superseded by [P2-06 example 17](P2-06-headless-api.md): uvicorn's `FORWARDED_ALLOW_IPS` replaces `TRUSTED_PROXY_HOPS`)
    - *Input:* The browser reaches the API through the Next.js server (the default compose setup), so the API sees the proxy's address.
    - *Result:* the client IP is the address `TRUSTED_PROXY_HOPS` entries from the right of `X-Forwarded-For` (default 1), falling back to the connection's address when the header is missing. With `TRUSTED_PROXY_HOPS=0` the header is ignored.
    - *Found during implementation:* Next.js 16 sets `X-Forwarded-For` to the socket address only when the request has none (`??=` in `base-server.js`), and passes a client-sent header through unchanged; `proxy.ts` cannot read the socket address. So the default of 1 is right when a reverse proxy in front of the web container appends the client address (the usual HTTPS setup) and the API port is not published to the internet. Without such a proxy, a client can forge the header to dodge the per-IP limit; the per-end-user, per-deployment, and active-run limits still hold. `docker/.env.example` and the guide say so.

11. **Keys are per workspace and never hold raw IPs**
    - *Input:* Two workspaces' deployments receive traffic.
    - *Result:* every key reads `ratelimit:{workspace_id}:{scope}:{id}`; IP keys use the SHA-256 of the IP. Keys expire one window after their last entry.

## 3. Access and limits

- `GET` and `PUT /console/api/deployments/{deployment_id}/rate-limits`: `AdminCaller` (`owner` or `admin`) of the deployment's workspace; another workspace's deployment returns `404` (`deployment_not_found`). Works for every deployment kind; session-start limits apply only to kinds with public session endpoints (`widget`, `standalone`).
- Checked on: `POST /widget/api/chat` (end user, deployment, active runs) and the three public session endpoints (IP). `console` and private `standalone` sessions need a signed-in account, so they get no IP limit.
- Operator ceilings (`RateLimitSettings`, all optional, unset or `0` means no ceiling): `RATE_LIMIT_CEILING_MESSAGES_PER_END_USER_PER_MINUTE`, `RATE_LIMIT_CEILING_MESSAGES_PER_DEPLOYMENT_PER_MINUTE`, `RATE_LIMIT_CEILING_MAX_ACTIVE_RUNS`, `RATE_LIMIT_CEILING_SESSION_STARTS_PER_IP_PER_MINUTE`; plus `TRUSTED_PROXY_HOPS` (default 1).
- Suggested defaults: 20 messages per end user per minute; 300 messages per deployment per minute; 20 active runs per deployment; 30 session starts per IP per minute. Stored per deployment as a `rate_limits` JSON column (`null` per field means the default).

## 4. Not in this step

- Per-API-key limits and the `blocking` timeout (step 6, same port).
- Daily or monthly quotas on tokens or cost (P7 model operations).
- Admin UI fields for these limits (step 8; this step ships the console endpoints only).
- Limits on reading history or run events.

## 5. Open questions

None. The defaults and the active-run cap were settled with the owner on 2026-12-08.
