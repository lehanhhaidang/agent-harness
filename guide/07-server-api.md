# Letting a Server Chat with an Agent (API)

An **API** deployment lets one of your servers send questions to an agent and get answers, for example an n8n workflow that relays Telegram messages, or your own backend. Servers sign in with an API key; browsers cannot use it.

## Setting it up in the Admin UI

1. In the agent, open **Deployments**, click **Add deployment**, and choose **API**.
2. On **Keys**, click **Create API key**:
   - **Name:** something that says who uses it, for example `Telegram bot`.
   - **Identity:** who the end user is.
     - **Server key:** your server calls as itself. It may name its own user with `external_user_id`, for example a Telegram chat id, so each user keeps their own history.
     - **Verified user token:** each request also carries a token for the end user, signed by your server like a widget's user token (see [05-website-widget.md](05-website-widget.md)).
3. Copy the key (`harness_sk_…`) right away. It is shown only once. Store it on your server, for example in the `HARNESS_API_KEY` environment variable.
4. On **Connect**, copy the ready-made **curl**, **Node.js**, or **Python** example.

Each API deployment can have up to 10 keys. The key list shows when each was last used.

- **Revoke** stops a key from its next request.
- Replacing a key with a new one keeps every user's conversation history.

## What the server sends

*For your developer.*

`POST /v1/chat/messages` with the header `Authorization: Bearer harness_sk_…` and a JSON body:

```json
{ "query": "What are your opening hours?", "external_user_id": "tg-123", "conversation_id": "latest" }
```

- `external_user_id`: your id for the end user, such as a Telegram chat id. Each one gets its own conversations, so users never see each other's history.
- `conversation_id`: `"latest"` continues the user's latest conversation, an id continues that conversation, and leaving it out starts a new one.
- `response_mode`: `"blocking"` (default) waits and returns JSON with `answer`, `sources`, `usage`, and `conversation_id`. `"streaming"` returns the answer as it is written, as server-sent events.
- `sources`: the documents the answer cites. A source with `position` 1 belongs to the `[1]` in the answer. To get answers without these marks, turn off **Show the sources under answers in the widget** in the agent's **Knowledge** page.
- With **Verified user token**, also send the user's token in the `X-Harness-User-Token` header.

`GET /v1/conversations` lists the user's conversations, and `GET /v1/runs/{run_id}` reads an answer later.

## Running a workflow

A key can also start workflows, from your server or from an AI tool that speaks MCP.

1. Publish the workflow, turn it on, and offer it as a tool in **Tools > Workflows**.
2. On the API deployment, tick it under **Workflows**. A key starts nothing that is not ticked.

`POST /v1/workflows/{name}/runs` starts it. `GET /v1/workflows` lists the names and what each one needs.

```json
{ "inputs": { "order": "A-1024" }, "external_user_id": "tg-123" }
```

- The answer has `run_id`, `status`, `outputs` (what the End step returns), and `error`. The HTTP status is `200` when the run ended, also when it failed, so read `status`.
- `202` means the run goes on: it took longer than the blocking limit, waits for someone, or was started with `"response_mode": "async"`. Read it later with `GET /v1/workflows/runs/{run_id}`, with the same `external_user_id`.
- An `Idempotency-Key` header makes a repeated request find the same run instead of starting another.
- Each start counts as a message in the deployment's limits.

**MCP:** point the client at `https://your-address/v1/mcp` (Streamable HTTP) with the same `Authorization` header. Each ticked workflow is a tool; `get_workflow_run` reads a slow one later.

## Limits and errors

- A blocking request waits up to 120 seconds by default. If the answer takes longer, it returns `504` with a `run_id` to read the answer later.
- A wrong, revoked, or missing key returns `401`.
- Each key may send 60 messages per minute by default. Change it on the deployment's **Limits** tab (**Messages per API key per minute**). Too many requests return `429` with a `Retry-After` header.
- Model errors return an error `code` and a matching HTTP status.

## Example: Telegram through n8n

An importable n8n workflow that receives Telegram messages, asks the agent through this API, and replies on Telegram is in the Agent Harness repository under `docs/examples/n8n-telegram`.
