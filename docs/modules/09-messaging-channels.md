# 9. Messaging channels

## What it does

A **connection** is a bot whose token is saved once in the workspace. It can be used in two ways:

- **Sending:** workflows post messages, photos, and files. Many workflows can share one bot.
- **Chatting:** people talk to an agent or a workflow through the bot. One bot serves one agent or one workflow.

Telegram and Discord are built in.

**Main features**

- Buttons for confirmations and choices.
- `/new` starts a new conversation.
- Open to anyone, or only to a list of users.
- In a Discord server, the bot answers when it is mentioned.
- The bot can be changed later without losing the deployment.

**Not supported yet:** Zalo, Messenger, Slack, and one conversation shared by a whole group.

## Technology and techniques

| Need | What we use | Why |
|---|---|---|
| New channels | A plugin with one interface for checking, sending, and buttons | The chat code does not know which channel is in use |
| Telegram, receiving | Webhook with a secret header, or long polling | Polling works without a public address |
| Discord, receiving | Gateway WebSocket through `discord.py` | No public address needed |
| Long-lived connections | One separate process per install | The API and workers stay free |
| Replies | One finished message instead of live edits | Platforms limit how often a message can be edited |
| Formatting | `telegramify-markdown` | Telegram has its own Markdown rules |
| Free workers | The run delivers its own answer when it ends | A few chats at once cannot block the workers |
| Repeated updates | Update ids are remembered for 24 hours | A message delivered twice is answered once |
| Failed sending | Retries after 10 seconds, 1 minute, and 5 minutes | Only when the platform surely did not accept the message |
| Private chats | Each chat place has its own conversation | A private chat never appears in a public channel |
| Bot tokens | Encrypted and never written to logs | The token is part of every Telegram address |

## Where the code is

`api/services/channels/`, `api/providers/channel/`, `api/adapters/channels/`, `api/tasks/channels.py`, `web/src/features/connections/`. User guide: [connections](../../guide/14-connections.md).

## Before you change it

### Must stay true

| Rule | Where it lives |
|---|---|
| A bot token never appears in an error or a log line | `providers/channel/` |
| One bot receives messages for one deployment only | `services/channels/` |
| A run delivers its own answer; no worker waits for it | `tasks/channels.py` |
| The same platform update is handled once | `mark_seen_update` in `adapters/channels/redis_state.py` |
| A message is sent again only when the platform surely did not accept it | `ChannelSendErrorKind` |
| Each chat place has its own conversation | `conversations.scope` |
| Messages from bots are ignored | `providers/channel/`, `channel_runner.py` |

### What changes together

**A new channel**

1. `ChannelName`, and a plugin in `providers/channel/` that implements `ChannelPlugin`.
2. How it receives messages: a webhook, polling, or a long connection held by the `channels` process.
3. The access and settings forms in `web/src/features/deployments/`, and the Send step in `web/src/features/workflows/send-settings.tsx`.
4. The texts in `en` and `vi`, and the guide.

| When you | Also change |
|---|---|
| Add a kind of button | Its prefix. `req:`, `wq:`, and `wf:` are taken, and Telegram allows 64 bytes in all |
| Change the length or format of messages | Splitting and captions, in `services/channels/composing.py` |
| Change who may write | Agents and workflows; both use the same access settings |

### Tests to run

```bash
# in api/
uv run pytest tests/unit/services/channels tests/unit/providers/test_telegram_channel.py tests/unit/providers/test_discord_channel.py tests/unit/test_channel_runner.py
uv run pytest tests/integration/adapters/test_channel_redis_state.py tests/integration/controllers/test_console_connections.py   # needs Docker

# in web/
pnpm vitest run src/features/deployments
```

These tests use fake platforms. Before a release, try one real bot on each channel, and ask its owner first.

### Already considered

| Idea | Decision |
|---|---|
| Editing a message while the answer is written | Refused. Platforms limit how often a message can be edited |
| A bot that belongs to one agent | Refused. Connections belong to the workspace, so workflows can share them |
| Letting a chat message answer an admin's approval | Refused. A visitor could approve their own request |
| Reading group messages that do not mention the bot | Put off until there is a real use |

## Sources

| Source | What we took |
|---|---|
| [Telegram Bot API](https://core.telegram.org/bots/api) | Webhooks, polling, buttons, and size limits |
| [Discord API](https://discord.com/developers/docs/reference) and [Gateway](https://discord.com/developers/docs/topics/gateway) | Sending and receiving |
| [LangBot](https://github.com/langbot-app/LangBot) | The Gateway for self-hosted installs, one final reply, marking the chosen button |
| [n8n](https://docs.n8n.io/) | One saved bot used by many workflows |
| Rasa and Botpress | Separating receiving from sending, and falling back to text |

**Our own choices:** connections belong to the workspace, not to an agent.
