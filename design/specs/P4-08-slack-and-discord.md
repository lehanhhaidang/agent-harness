# P4-08: Slack and Discord

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Add connector plugins for Slack and Discord, for internal bots, with roles mapped from the workspace user. ([P4 step 8](../phases/P4.md#8-slack-and-discord)).

## 2. Behavior (outline)

Sources: the platform's official API documentation (read it before writing the full spec); n8n's nodes for reference only, no code copied.

- Slack: Events API with signing secret check (`X-Slack-Signature`), bot token (encrypted), replies in thread, Block Kit buttons for input requests (interactivity endpoint); role mapping by Slack user id or email (`users:read.email`).
- Discord: interactions endpoint with Ed25519 signature check, bot token, slash command or mention to ask, message components (buttons) for input requests; role mapping by Discord user id or guild role.
- Slack's 3-second acknowledgement and Discord's deferred responses: acknowledge at once, answer when the run ends.

## 3. Access and limits

- Owners and admins configure; channel users act only through their role's policy. P2 rate limits apply per channel user.

## 4. Not in this step

- Account linking; channels beyond this step.

## 5. Open questions

- Check current Slack and Discord app requirements (scopes, intents) before coding.
