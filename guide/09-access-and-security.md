# Access and Security

Agent Harness keeps one rule everywhere: **an end user only gets answers and sources from knowledge their role is allowed to read.**

## Who can read which knowledge

Access is set in two places:

1. **Knowledge base:** on its **Settings**, **Who may read it** lists the agent roles allowed to read it. A new knowledge base allows nobody.
2. **Document:** by default a document follows its knowledge base. To keep a sensitive document from some of those roles (for example a management policy inside an HR knowledge base), set the document's **Who may read it** to fewer roles.

You cannot remove a role from a knowledge base while a document is limited to that role. Change the document first.

At chat time, documents a user may not read are filtered out during the search itself. The model never sees them, and they never appear as sources. A user with several roles may read what any of their roles may read.

## How end users are identified

- **Anonymous visitors** of a widget or a public chat page get the single role chosen for them. Give that role public knowledge only, such as FAQs and public product information.
- **Signed-in users** of your website get their roles from a short-lived token signed by your website's server. Nothing typed in the chat can change a user's identity or role.
- **Workspace accounts** on a private chat page get the agent role chosen for their workspace role. The Setup Agent acts as the owner or admin who chats with it, with no more rights than they have.
- **Servers** using the API get roles from their API key or from the user token they send.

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

## Keys and backups

- Provider API keys and external connection keys are stored encrypted with the server's master key (`HARNESS_SECRET_KEY`).
- If the master key was generated automatically, it lives in the `harness-storage` volume. Back up that volume together with the database.
- Never change or lose the master key after keys are saved: they could no longer be read, and would have to be entered again on **Model providers** and **External connections**.
- Private signing keys and API keys are shown only once and are not stored by Agent Harness. If one is lost, generate or create a new one and remove the old one.
