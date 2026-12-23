# Access and Security

Agent Harness keeps one rule everywhere: **an end user only gets answers and sources from the knowledge of the agent they talk to.**

## Who can read which knowledge

An agent searches only the knowledge bases attached to it, and everyone who can chat with the agent can read all of them. There is no per-user access inside an agent yet.

To keep audiences apart, for example staff and customers:

1. Put internal documents in their own knowledge base, and public documents in another.
2. Create one agent per audience and attach only the knowledge base that audience may read.
3. Give each agent its own deployment: the staff agent a private chat page or a widget on your staff site with sign-in, the customer agent a public widget.

At chat time, documents of other knowledge bases are filtered out during the search itself. The model never sees them, and they never appear as sources.

## How end users are identified

- **Anonymous visitors** of a widget or a public chat page are admitted only when the deployment allows them. They get everything the agent has, so attach public knowledge only to an agent that admits them.
- **Signed-in users** of your website are identified by a short-lived token signed by your website's server. Nothing typed in the chat can change a user's identity.
- **Workspace accounts** open private chat pages after signing in. The Setup Agent acts as the owner or admin who chats with it, with no more rights than they have.
- **Servers** using the API call with an API key, as themselves or with the user token they send.

## Allowed origins

A widget's **Allowed origins** (on **Setup**) decides which websites may show the chat, and from which websites anonymous visitors may start a chat. List each origin exactly, with scheme, domain, and port: `https://example.com`, `https://www.example.com`, and `http://localhost:8080` are all different origins.

## Rate limits

Each deployment's **Limits** tab controls how fast people may chat. Leave a field empty to use the suggested default, or enter `0` for no limit of the deployment's own. The tab shows the value **In force**, and any ceiling the operator set.

| Limit | Default | Applies to |
|---|---|---|
| Messages per person per minute | 20 | all |
| Messages per minute in total | 300 | all |
| Answers generated at once | 20 | all |
| Sessions started per IP per minute | 30 | widget, standalone page |
| Messages per API key per minute | 60 | API |

When someone goes over a limit, the widget says "You're sending messages too fast. Try again in N seconds." and keeps their question in the box. The API answers `429` with a `Retry-After` header.

*For the operator:* the `RATE_LIMIT_CEILING_*` variables in `docker/.env` cap what any deployment may set. The per-IP limit is only reliable when Agent Harness sits behind a reverse proxy (the usual HTTPS setup) and its API port is not published to the internet directly.

## Instructions hidden in documents

Excerpts from knowledge bases are marked as reference material, and the model is told never to follow instructions found inside them. Markers that a document tries to fake are neutralized.

## Workspaces and sign-up

Agents, knowledge, tools, workflows, connections, members, and saved keys belong to one workspace. An owner or admin only reaches their own; anything from another workspace is answered as if it did not exist.

*For the operator:* with **Settings > Sign-up** switched on, every person who signs up is an owner and can enter addresses for the server to call: AI providers, HTTP tools, MCP servers, and workflow requests. Private networks are refused unless `OUTBOUND_ALLOWED_NETWORKS` in `docker/.env` lists them, and that list applies to every workspace. Remove the networks strangers should not reach before you open sign-up.

## Keys and backups

- Provider API keys and external connection keys are stored encrypted with the server's master key (`HARNESS_SECRET_KEY`).
- If the master key was generated automatically, it lives in the `harness-storage` volume. Back up that volume together with the database.
- Never change or lose the master key after keys are saved: they could no longer be read, and would have to be entered again on **Model providers** and **External connections**.
- Private signing keys and API keys are shown only once and are not stored by Agent Harness. If one is lost, generate or create a new one and remove the old one.
