# P4-07: Zalo OA and Messenger

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Add connector plugins for Zalo Official Account and Facebook Messenger. ([P4 step 7](../phases/P4.md#7-zalo-oa-and-messenger)).

## 2. Behavior (outline)

Sources: the platform's official API documentation (read it before writing the full spec); n8n's nodes for reference only, no code copied.

- Zalo OA: OA access token with refresh (encrypted), webhook signature check, user id per OA, text replies, quick-reply buttons for `confirm` and `choose`; respect Zalo's rules on when an OA may reply.
- Messenger: Page access token (encrypted), webhook verification (`hub.challenge`) and `X-Hub-Signature-256` check, PSID per page, replies within the 24-hour messaging window, quick replies or button templates for input requests.
- Outside a reply window the answer is dropped with a logged reason; background-run deliveries to these channels follow the same rule.

## 3. Access and limits

- Owners and admins configure; channel users act only through their role's policy. P2 rate limits apply per channel user.

## 4. Not in this step

- Account linking; channels beyond this step.

## 5. Open questions

- Check each platform's current reply-window and approval requirements; Zalo OA token refresh flow.
