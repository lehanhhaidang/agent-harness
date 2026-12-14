# P4-06: Channel connector layer and Telegram

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Add the channel connector layer (a plugin interface: verify webhook, normalize sender and message, send reply, render input requests) with channel deployments and channel identity, and its first plugin, Telegram. ([P4 step 6](../phases/P4.md#6-channel-connector-layer-and-telegram)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; check the current external documentation named there before writing the full spec.

- Setup: the admin enters the bot token (encrypted); Agent Harness calls `setWebhook` with a random `secret_token` and checks `X-Telegram-Bot-Api-Secret-Token` on every update; wrong token `401`.
- Each Telegram chat becomes an end user `external:<chat_id>` of the deployment; role from the deployment's fixed role, or from the explicit per-user list (P2 role mapping with the channel user id as the value).
- A message starts a chat run; the answer is sent with `sendMessage` when finished (typing indicator while working); long answers are split at Telegram's limit.
- Input requests: `confirm` and `choose` as inline keyboards; `callback_query` answers them; `form` requests send a link to a secure page instead of asking for secrets in Telegram.
- Rate limits from P2 apply per Telegram user; `/start` and `/new` commands start a new conversation.

## 3. Access and limits

- Owners and admins configure; end users act only through their role's policy. Limits follow the phase plan's suggested defaults, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None on identity or replies (settled 2026-12-09: fixed role plus per-user list; one message when finished). Check before coding: the current Telegram Bot API for `setWebhook`, `secret_token`, and message limits.
