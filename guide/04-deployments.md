# Deployments: How People Reach a Chatbot

A **deployment** is one way people reach an agent. An agent can have several, each with its own access rules and limits. Open the agent and choose **Deployments** to see them as cards; click **Manage** on a card to change it, or **Add deployment** to create another.

## The three kinds

| Kind | Use it to | Details |
|---|---|---|
| **Widget** | Put a chat window on your website. | [05-website-widget.md](05-website-widget.md) |
| **Standalone page** | Give people a full-page chat at its own address (`/s/…`), public or for workspace accounts only. | [06-chat-pages-and-members.md](06-chat-pages-and-members.md) |
| **API** | Let a server chat with the agent, for example an n8n workflow or a Telegram bot. | [07-server-api.md](07-server-api.md) |

A new agent has no deployment: add one when people should reach it. An agent used only in workflows or as a tool for other agents needs none. A new deployment starts turned off. Any deployment can be deleted at the bottom of its **Manage** page (for a channel, remove its bot there), and an agent can have up to 20.

The assistant inside the Admin UI is the Setup Agent, not one of your agents. See [13-setup-agent.md](13-setup-agent.md).

## The tabs of a deployment

**Manage** opens these tabs. Some only appear for some kinds.

- **Setup:** the name, **Turned on**, and **Allow users to view and reload past conversations**. A widget also has **Allowed origins** here.
- **Identity:** who may chat.
  - Widget: anonymous visitors and sign-in from your website.
  - Standalone page: public or private.
  - API: the identity of each API key.
- **Keys:** the values and keys the deployment needs.
  - Widget: the **Agent code**, the **Site key**, and **Signing keys**.
  - API: **API keys**.
  - A standalone page has no Keys tab.
- **Limits:** how fast people may chat. See [09-access-and-security.md](09-access-and-security.md).
- **Connect:** ready-to-copy code filled in with this deployment's values, **Copy prompt for AI**, and the **Token Inspector**. For a standalone page it shows the page address.

## What people get

Everyone who reaches the agent through any of its deployments gets the same prompt, knowledge, and tools. To give an audience something different, create another agent and deploy it on its own. See [09-access-and-security.md](09-access-and-security.md).

## Turning a deployment off

Turn off **Turned on** on the **Setup** tab to stop a deployment without deleting it. Deleting a deployment also deletes its conversations and keys.
