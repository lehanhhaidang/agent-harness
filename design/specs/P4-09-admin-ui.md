# P4-09: Admin UI for agents

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Admin pages for triggers, destinations, background run history, the channel deployments, and the Setup Agent. ([P4 step 9](../phases/P4.md#9-admin-ui)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; check the current external documentation named there before writing the full spec.

- App menu **Automations**: triggers (schedule and webhook), their destinations, and run history with status and links to the transcript.
- Deployments: a card per channel deployment with Setup (credentials, webhook status), Identity & roles (fixed role and per-user mapping), Limits, Connect (bot or page link).
- The Setup Agent's app shows **Restore defaults**.
- Guide pages for automations, Telegram, and the Setup Agent.

## 3. Access and limits

- Owners and admins configure; end users act only through their role's policy. Limits follow the phase plan's suggested defaults, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None beyond the phase plan.
