# Deployments: How People Reach a Chatbot

A **deployment** is one way people reach an app. An app can have several, each with its own access rules and limits. Open the app and choose **Deployments** to see them as cards; click **Manage** on a card to change it, or **Add deployment** to create another.

## The four kinds

| Kind | Use it to | Details |
|---|---|---|
| **Widget** | Put a chat window on your website. | [05-website-widget.md](05-website-widget.md) |
| **Standalone page** | Give people a full-page chat at its own address (`/s/…`), public or for workspace accounts only. | [06-chat-pages-and-members.md](06-chat-pages-and-members.md) |
| **API** | Let a server chat with the app, for example an n8n workflow or a Telegram bot. | [07-server-api.md](07-server-api.md) |
| **Admin console** | Show the app as the assistant inside this Admin UI. | [06-chat-pages-and-members.md](06-chat-pages-and-members.md) |

Every new app starts with one widget. That first widget cannot be deleted; other deployments can. An app can have up to 20 deployments.

## The tabs of a deployment

For a widget, standalone page, or API deployment, **Manage** opens these tabs. Some only appear for some kinds. The **Admin console** card opens a single panel instead (**Set up**).

- **Setup:** the name, **Turned on**, and **Allow users to view and reload past conversations**. A widget also has **Allowed origins** here. You can delete the deployment from this tab.
- **Identity & roles:** who may chat and which app role they get.
  - Widget: anonymous visitors, sign-in from your website, and role mapping.
  - Standalone page: public or private, and the role for each kind of visitor.
  - API: role mapping for user tokens.
- **Keys:** the values and keys the deployment needs.
  - Widget: the **App code**, the **Site key**, and **Signing keys**.
  - API: **API keys**.
  - A standalone page has no Keys tab.
- **Limits:** how fast people may chat. See [09-access-and-security.md](09-access-and-security.md).
- **Connect:** ready-to-copy code filled in with this deployment's values, **Copy prompt for AI**, and the **Token Inspector**. For a standalone page it shows the page address.

## Roles a deployment gives

A deployment decides which app role each person gets. A role must have a published prompt to work. When a deployment gives a role without one, the role is shown as "prompt not published", and chats with it fail until you publish. The app's readiness checklist also flags it.

## Turning a deployment off

Turn off **Turned on** on the **Setup** tab to stop a deployment without deleting it. Deleting a deployment also deletes its conversations, keys, and role mappings.
