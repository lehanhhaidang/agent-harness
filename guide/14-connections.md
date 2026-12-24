# Connections

This page holds two things: the bots and accounts that send messages, and the [HTTP credentials](#http-credentials) that workflows use to call other services.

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

## HTTP credentials

An **HTTP credential** is a token or key that **HTTP Request** steps send, saved once for the workspace. A step only names the credential, so the secret never appears in the workflow, its run history, or an exported file.

1. Open **Connections** and click **Add credential** under **HTTP credentials**.
2. Choose how the service expects it:

   | Sent as | What is sent | Example service documentation |
   |---|---|---|
   | Bearer token | `Authorization: Bearer <token>` | "Send your API token as a bearer token" |
   | User name and password | `Authorization: Basic ...` | "Use HTTP basic authentication" |
   | Header | A header you name | "Send your key in `X-Api-Key`" |
   | Query parameter | `?<name>=<value>` in the address | "Add `api_key` to the URL" |

3. Enter the **allowed hosts**, one per line: `api.example.com`, or `*.example.com` for its subdomains (not `example.com` itself). Do not enter `https://`, a port, or a path.
4. In the workflow, open the HTTP Request step and choose the credential.

How it behaves:

- The host is checked before every request, including each page of a paged answer. If the address leads to a host that is not allowed, the step fails and nothing is sent.
- A credential is only sent over https, except to networks the operator allowed.
- Redirects are never followed, so a service cannot pass the credential on to another one.
- If the service repeats the secret in its answer, it is replaced with `***`. Secrets shorter than 8 characters are not replaced, because they are often ordinary text.
- Adding a host asks for the secret again, so someone who can edit a credential but does not know it cannot send it to their own server. Removing a host does not.
- There is no **Check** button: every service has its own rules. Run the step to see whether the service accepts the credential.
- A credential that a workflow uses, in its draft or its published version, cannot be deleted.
- An imported workflow asks which of your credentials to use.
- A workspace can have up to 50 credentials. The system admin can change this in **Settings > Limits**.

## A bot that runs a workflow

A Telegram or Discord bot can start a workflow instead of talking to an agent, and so can a website widget and the server API. Every message starts one run, and the run answers it.

1. In the workflow, open **Start** and tick **From a chat message**.
2. Under **Where people write**, click **Connect a bot**, choose the connection, and choose who may write to it. There is no default, because a message starts real work.
3. Answer the person: give **End** an output, or add a **Reply in chat** step where the answer should go out. A run that used Reply sends nothing more from End.
4. Publish the workflow and turn it on. Until then the bot says it is not available.

- Later steps read the message as `start.message.text`, a command such as `/price 5` as `start.message.command` and `start.message.args`, and the sender as `start.message.sender.id`. Names come from the chat app and prove nothing: decide by the id.
- **When an earlier message is still being answered**, a new one waits (5 by default), is refused, or is answered at the same time. This counts for each conversation on its own.
- To ask something, tick **Wait for the person's answer** on the Reply step. The next message of that person is `answer`, and a pressed button is `button`. Without an answer in time the step fails; `/new` drops the question.
- A button can open an address or give a value back. A value button on a step that waits answers it. Anywhere else it starts the workflow of the bot, with the value as `start.message.button`.
- **Add a widget or API** makes a deployment that talks to the workflow. It starts switched off; its page is the same as for an agent ([Deployments](04-deployments.md)). There, a question from the workflow ends the answer, and the next message answers it. Buttons and files are not shown outside chat apps.
- In a Discord server the bot only reads messages that mention it, so people answer a question with a mention or a button.
- When a run fails, the person reads the sentence you set, not the error.
- A test run takes a sample message and sends nothing to anyone.
- A bot serves one agent or one workflow. Deleting the workflow frees its bots.
- An agent's workflow can use **Reply in chat** too: it answers in the conversation the agent was having.
