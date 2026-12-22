# Connections

A **connection** is a bot or an account on a messaging platform, saved once for the whole workspace. Telegram is the first platform.

Connections are used in two ways:

- **Sending:** a workflow posts a message through a connection, for example a news summary every morning. Any number of workflows can send through the same bot.
- **Chatting:** an agent is deployed on a connection, so people talk to the agent through that bot. A bot receives messages for one deployment only.

Sending from workflows works today (see "Sending from a workflow" below). Telegram deployments are being added.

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

## Sending from a workflow

Add a **Send message** step (in the **Channels** group of the canvas) and fill in:

- **Connection:** the bot that sends.
- **Chat:** where the message goes.
  - Click **Recent chats** to pick a chat the bot has seen.
  - Or type a chat id, or `@name` for a public channel.
- **Message:** the text. It can use earlier steps, for example `{{summary.text}}`.
- **Format:**
  - **Markdown** (the default) shows bold, italic, code, and links the way Telegram does. Use it for text written by an AI step.
  - **Plain text** sends the message exactly as written.
- **Allow @everyone, @here, and role mentions** (Discord only, off by default): when off, these appear as plain text and notify nobody. A Discord deployment has the same setting for the agent's answers.

Telegram has rules about who a bot may write to:

- A bot cannot write first to a person. The person must open the bot and press **Start** (or send `/start`) once.
- To post in a channel or group, add the bot to it as an **admin**.
- If a chat is missing from **Recent chats**, do one of these, then click **Recent chats** again.

How sending behaves:

- A message longer than Telegram's limit (4096 characters) is sent as several messages, in order. The step outputs their ids as `message_ids`.
- When Telegram cannot be reached or asks to slow down, the step waits and tries again after 10 seconds, 1 minute, then 5 minutes. Parts already sent are not sent again. Each failed try is listed on the step in the run.
- When Telegram refuses the message, the step fails at once with the reason. For example, the person blocked the bot, or the bot is not an admin of the channel.
- If the worker stops in the middle of sending, the step fails with "may or may not have arrived" instead of sending again, so nobody gets the message twice. Check the chat.
- **Test run** really sends: the test-run dialog says so when the workflow has a Send message step.

## Checking, editing, and deleting

- **Check** asks Telegram again whether the token still works. If the token was revoked in @BotFather, the connection shows **Needs attention** with Telegram's reason. Paste a new token with **Edit** to fix it.
- **Edit** changes the name, or replaces the token. A new token is checked before it is saved. The masked token can be left as it is.
- **Delete** removes the saved token; the bot itself stays on Telegram. A connection that a workflow or deployment uses cannot be deleted. **Used by** on its row says where it is used: a workflow counts when its draft or its published version has a Send message step on that connection.
- A revoked token found while sending also marks the connection **Needs attention**.
