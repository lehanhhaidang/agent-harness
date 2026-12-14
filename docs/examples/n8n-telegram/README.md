# Telegram bot through the headless API (n8n)

An importable [n8n](https://n8n.io) workflow that answers Telegram messages with a Agent Harness app:

```
Telegram Trigger → Ask Agent Harness (POST /v1/chat/messages) → Reply
```

Each Telegram chat is its own user (`external_user_id = tg-<chat id>`), so it keeps its own history and rate limit, and `conversation_id: "latest"` continues its most recent conversation. The workflow file holds no key, token, or credential: you create those in n8n.

## Set up

1. **In Agent Harness:** open the app → **Deployments** → **Add deployment → API**, turn it on, and on **Keys** create an API key with **Fixed roles** (the role the bot's users get). Copy the key (`harness_sk_…`); it is shown once.
2. **In n8n, create two credentials:**
   - **Telegram API** with your bot's token from [@BotFather](https://t.me/BotFather).
   - **Header Auth** with name `Authorization` and value `Bearer harness_sk_…`.
3. **Import** `workflow.json` (Workflow menu → **Import from File**).
4. Open **Ask Agent Harness**: set the URL to your Agent Harness address followed by `/v1/chat/messages`, and choose the Header Auth credential. Open **Telegram Trigger** and **Reply** and choose the Telegram credential.
5. **Activate** the workflow and send your bot a message.

n8n must reach Agent Harness, and Telegram must reach n8n's webhook (n8n needs a public HTTPS address for the Telegram Trigger).

## What the request looks like

```json
{
  "query": "How many leave days do I get?",
  "external_user_id": "tg-123456789",
  "conversation_id": "latest",
  "response_mode": "blocking"
}
```

The reply node sends the response's `answer`. The response also has `sources`, `usage`, and `conversation_id` (see `guide/07-server-api.md`).

## Errors

On an error the HTTP Request node fails and n8n stops the run:

| Status | `code` | Meaning |
|---|---|---|
| 401 | `invalid_api_key` | The key is wrong, revoked, or its deployment is off. |
| 429 | `rate_limited` / `too_many_active_runs` | Too many messages; `Retry-After` says when to try again. |
| 504 | `blocking_timeout` | The answer took longer than the API's blocking timeout; read it later with `GET /v1/runs/{run_id}`. |
| 502 / 503 | a model error code | The model provider failed or is out of quota. |

To answer the user anyway, open **Ask Agent Harness → Settings → On Error → Continue (using error output)** and connect the error output to a Telegram node that sends a short apology.

The node waits up to 150 seconds, a little more than the API's default blocking timeout (120 seconds). Telegram limits a message to 4096 characters; long answers need a step that splits them.
