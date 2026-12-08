# Headless API (`/v1`)

Servers (for example an n8n workflow relaying Telegram) chat with an app through an `api` deployment.

1. Create the deployment: `PUT /console/api/apps/{app_id}/deployments/api` with `{ "enabled": true }`.
2. Create a key: `POST /console/api/deployments/{deployment_id}/api-keys` with `{ "name": "Telegram bot", "identity_mode": "fixed_roles", "role_ids": ["<role id>"] }`. The `secret` (`beso_sk_…`) is shown once.
3. Chat: `POST /v1/chat/messages` with `Authorization: Bearer beso_sk_…` and `{ "query": "…", "external_user_id": "tg-123", "conversation_id": "latest" }`. `response_mode` is `blocking` (JSON, the default) or `streaming` (the widget's event stream).

- `verified_user` keys take identity and roles from a host-signed ES256 token in `X-Beso-User-Token`, checked like widget host tokens.
- Rotating a key keeps each user's history; a revoked key fails on its next request.
- A blocking request waits up to `API_BLOCKING_TIMEOUT_SECONDS` (default 120), then returns `504` with the `run_id` to read later at `GET /v1/runs/{run_id}`. Model errors return their HTTP status with a `code`.
- Keys are for servers only; `/v1` sends no CORS headers. Each key is limited to 60 messages per minute by default (`messages_per_api_key_per_minute` in the deployment's rate limits).

An importable n8n workflow that relays Telegram messages through `/v1` is in [docs/examples/n8n-telegram](../docs/examples/n8n-telegram/README.md).
