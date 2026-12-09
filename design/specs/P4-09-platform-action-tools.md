# P4-09: Platform action tools

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Let agents and workflows act on channel platforms with the connectors' credentials: post to a Facebook Page, post to a Telegram channel, and send Zalo OA messages where allowed. ([P4 step 9](../phases/P4.md#9-platform-action-tools)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; the reference platform's workflow code for patterns (read, not copied).

- `facebook_page_post(text, image_url?)`: Graph API Page feed or photo post with the Page token from the Messenger connector; returns the post id and link.
- `telegram_channel_post(channel, text, image_url?)`: the bot must be an admin of the channel.
- `zalo_oa_message(...)`: only the message kinds Zalo allows outside a reply window.
- All require approval by default (P3 policy); the audit log records the posted content.

## 3. Access and limits

- Owners and admins build and publish; runs act through the roles chosen for their agent and tool nodes. Limits follow the phase plan, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- Check Facebook's permission (`pages_manage_posts`) and app review, and Zalo's broadcast rules.
