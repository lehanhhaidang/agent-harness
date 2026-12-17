# Connections

A **connection** is a bot or an account on a messaging platform, saved once for the whole workspace. Telegram is the first platform.

Connections are used in two ways:

- **Sending:** a workflow posts a message through a connection, for example a news summary every morning. Any number of workflows can send through the same bot.
- **Chatting:** an agent is deployed on a connection, so people talk to the agent through that bot. A bot receives messages for one deployment only.

Sending from workflows and Telegram deployments are being added. Today a connection can be added, checked, renamed, and deleted.

## Adding a Telegram bot

1. In Telegram, open a chat with **@BotFather** and send `/newbot`. Choose a name and a username ending in `bot`. BotFather answers with a **token** such as `123456789:AA...`. For an existing bot, send `/token`.
2. In Agent Harness, open **Connections** and click **Add connection**.
3. Choose **Telegram**, give the connection a name you will recognize (for example "News bot"), and paste the token.
4. Click **Add connection**. Agent Harness asks Telegram who the token belongs to, then saves it. The row shows the bot's username, for example `@dang_news_bot`.

The token is stored encrypted and is never shown again in full. Anyone with the token controls the bot, so do not share it.

Things to know:

- A wrong or revoked token is refused, and nothing is saved.
- One bot can be connected only once in the whole installation, because Telegram delivers a bot's messages to one place.
- A workspace can have up to 20 connections.

## Checking, editing, and deleting

- **Check** asks Telegram again whether the token still works. If the token was revoked in @BotFather, the connection shows **Needs attention** with Telegram's reason. Paste a new token with **Edit** to fix it.
- **Edit** changes the name, or replaces the token. A new token is checked before it is saved. The masked token can be left as it is.
- **Delete** removes the saved token; the bot itself stays on Telegram. A connection that a workflow or deployment uses cannot be deleted. **Used by** on its row says where it is used.
