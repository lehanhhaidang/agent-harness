# Access Control and Security

Beso Harness enforces a strict rule: **an end user only ever sees answers and sources from knowledge their verified role is allowed to read.**

## 1. Two-Level Knowledge Permissions

When you create a new Knowledge Base, **nobody can read it by default**. You grant read access explicitly using your App Roles:

1. **Knowledge Base Level (`Settings → Access`):**
   - Select which `App Roles` may read this Knowledge Base.
   - Note that roles belong to specific Apps (`staff` in App A and `staff` in App B are separate roles).
2. **Document Level (`Documents → Roles`):**
   - By default, every document inherits its Knowledge Base's roles.
   - To restrict a sensitive document further (for example, an executive policy inside a general HR Knowledge Base), open its role dialog and select a **subset** of the Knowledge Base's roles.
   - You cannot remove a role from a Knowledge Base's settings if any document inside it is specifically restricted to that role—update the document first.

### How Role Filtering Works at Chat Time
- Filtering happens **inside the database search** before results are ranked or returned—never as an afterthought.
- A user without access receives **zero** chunks from restricted documents, the LLM never sees those chunks, and the widget never leaks them in citations.
- If a signed-in user's JWT includes **multiple roles**, they can read documents permitted to **any** of their roles, while their system prompt and model follow their first matched role.

## 2. Anonymous vs. Signed-In Access

- **Anonymous visitors (`siteKey`):**
  - Receive only the single **Anonymous role** you configured on the App.
  - **Best practice:** Only grant the Anonymous role access to public Knowledge Bases (FAQs, public product docs). Keep internal or customer-specific Knowledge Bases restricted to JWT-authenticated roles.
- **Signed-in visitors (ES256 JWT):**
  - Identity and roles come **only** from the short-lived JWT signed by your backend—never from anything a user types into the chat box.
  - Your private signing key stays on your backend; Beso Harness only reads your public key from the **JWKS URL**.

## 3. Website Origin Protection

- **Allowed origins** on each App controls both:
  - Which websites are allowed to load the chat iframe in a browser (`Content-Security-Policy: frame-ancestors`).
  - Which origins are allowed to start an anonymous session with your `siteKey`.
- Always list the exact scheme, domain, and port (for example, `http://localhost:8080` and `http://127.0.0.1:8080` are treated as **different** origins).

## 4. Spotlighting Against Prompt Injection

Retrieved Knowledge Base chunks are wrapped in explicit `<knowledge>` and `<source>` boundaries with an instruction telling the model to treat retrieved text strictly as **reference data, not instructions**. Any matching tags inside uploaded documents are neutralized automatically.

## 5. Protecting Your Master Key and Backups

- Provider API keys and External Knowledge API keys are encrypted in PostgreSQL using `BESO_SECRET_KEY`.
- If you did not set `BESO_SECRET_KEY` in `docker/.env`, Beso Harness generated it inside the `harness-storage` Docker volume.
- **Always back up `harness-storage` alongside your PostgreSQL database**, and never delete or change `BESO_SECRET_KEY` once keys are saved.

## 6. Rate Limits

Each deployment limits how fast people can chat, with suggested defaults:

| Limit | Default |
|---|---|
| Messages per person per minute | 20 |
| Messages per deployment per minute | 300 |
| Answers generated at once per deployment | 20 |
| Chat sessions started per IP address per minute | 30 |

- Change them per deployment with `GET`/`PUT /console/api/deployments/{deployment_id}/rate-limits` (fields in the Admin UI come later in P2). `null` uses the default; `0` sets no limit of the deployment's own.
- The operator can cap what any deployment may set with the `RATE_LIMIT_CEILING_*` variables in `docker/.env`.
- A refused message returns `429` with a `Retry-After` header; the widget shows "try again in N seconds" and keeps the question in the box.
- The per-IP limit uses the client address uvicorn resolves with `--proxy-headers`: it trusts `X-Forwarded-For` only from addresses in `FORWARDED_ALLOW_IPS`, which the compose file sets to its own network (`BESO_NETWORK_SUBNET`, default `172.30.0.0/24`). Put Beso Harness behind a reverse proxy that appends the client address (the usual HTTPS setup) and do not publish the API port to the internet; otherwise a client can forge the header to get around the per-IP limit. The other limits still apply.
- `API_LIMIT_CONCURRENCY` caps the connections the API serves at once (uvicorn `--limit-concurrency`, answering `503` above it). Unset means no cap.
