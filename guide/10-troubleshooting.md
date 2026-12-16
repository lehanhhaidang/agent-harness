# Troubleshooting

When a chat does not work, open the agent's **Overview** first: its readiness checklist names what is missing and links to the fix. The messages below are what end users or admins see.

## Messages in the chat

| Message | Cause and fix |
|---|---|
| This chat is not set up yet. | The user's role has no published prompt, or no model, or the model's provider is not connected. Publish the role's prompt (**Roles & prompts**) and check the model and **Model providers**. |
| The assistant is unavailable right now. Try again later. | The AI provider failed: a bad key, no credit left, or an outage. Use **Test connection** on **Model providers**. |
| This chat does not exist. | The `appCode` in the website code is wrong. Copy the code again from the widget's **Connect** tab. |
| This chat cannot be used on this site. | The website's origin is not in the widget's **Allowed origins** (**Setup** tab). Check `http` or `https`, `www`, and the port. |
| Sign in on this site to use the chat. | Anonymous visitors are not allowed (or the site key is wrong), and the page has no sign-in token. Turn on **Allow anonymous visitors** on **Identity & roles**, or add sign-in. |
| This chat is not set up for signed-in users. | The widget has no signing key and no JWKS URL. Add one on **Keys** or **Identity & roles**. |
| Your sign-in has expired. Reload the page. | The user's token was rejected: expired, wrong issuer or audience, wrong key, or the JWKS URL cannot be reached. Paste the token into the **Token Inspector** (**Connect** tab) to see the reason. |
| Your account cannot use this chat. | None of the token's roles matches an agent role. Check the role names and the **Role mapping**. |
| You're sending messages too fast. Try again in N seconds. | The person reached a rate limit. Wait, or raise the limit on the deployment's **Limits** tab. |
| The assistant is busy right now. Try again in a few seconds. | Too many answers are being generated at once on this deployment. Wait, or raise **Answers generated at once**. |
| Conversation history is turned off for this chat. | History is off on the deployment's **Setup** tab. |

## Chat pages and the Setup Agent

| Message | Cause and fix |
|---|---|
| This chat page does not exist or is turned off. | The page address is wrong, or the standalone deployment is turned off. |
| Your workspace role does not have an agent role assigned on this chat page. | On the private page's **Identity & roles**, choose an agent role for this workspace role (owner, admins, or members). |
| The Setup Agent shows a key form instead of a chat. | No provider key is saved, or the provider of its model lost its key. Enter a key in the form, or save one on **Model providers**. |
| The Setup Agent does not appear. | It was turned off. Turn it on under **Setup Agent** on **Model providers**. |
| The Setup Agent says it cannot do something. | Deleting, members, tools, keys, and limits are left to you on purpose. Open the page it names. |
| A member's **Your chats** is empty. | No private standalone page gives members a role yet. |

## Knowledge bases

- **A user gets no answer from a document:**
  1. Check the knowledge base's **Who may read it** and the document's **Who may read it**. New knowledge bases allow nobody.
  2. Check the agent's **Knowledge** page: is the base attached, and is the **Score threshold** too high?
  3. Try the same question and role in the base's **Retrieval test**.
- **A scanned PDF fails with no text:** the built-in reader only reads selectable text. Ask the operator to install Docling or Unstructured, then choose it as the **Reader**.
- **Vietnamese text looks garbled:** the file uses an old font encoding (TCVN3 or VNI). Convert it to Unicode and upload it again.
- **A document is stuck or failed:** click **Re-index** on it.
- **An embedding model is rejected for its size:** models with more than 4,000 dimensions are not supported. Use one with fewer, for example `text-embedding-3-small`.

## Admin UI

- **Setup rejects my email:** domains such as `.test` and `.local` are reserved. Use a real domain.
- **A prompt variable stays empty:** write it with the `user.` prefix, for example `{{user.name}}`. User details only exist for signed-in users.
- **Generating a key pair says it needs HTTPS or localhost:** the browser only creates keys on a secure page. Open the Admin UI over HTTPS, or on `localhost`.
- **Saved provider keys stopped working after a server move:** the master key changed or was lost. Enter the keys again on **Model providers**.

## For the operator

```bash
# API and worker logs
docker compose -f docker/docker-compose.yaml logs -f api worker
# Admin UI and widget logs
docker compose -f docker/docker-compose.yaml logs -f web
# Service health
docker compose -f docker/docker-compose.yaml ps
```

If the widget is blank right after the services restart, wait a few seconds for `web` to finish starting and reload the page.
