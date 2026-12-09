# P4-05: Destinations

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Deliver a background run's result to a Telegram chat, an email address, or a webhook, with retries and a delivery log. ([P4 step 5](../phases/P4.md#5-destinations)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; check the current external documentation named there before writing the full spec.

- Destination types: a channel (any channel deployment and a recipient id, for example a Telegram chat), email (SMTP settings from P3, recipients), webhook (URL through the guarded client, signed body).
- A trigger has zero or more destinations; each delivery is a task with retries (3, backoff) and a log row (status, response code, error).
- Failed deliveries do not fail the run; they show in the run history.

## 3. Access and limits

- Owners and admins configure; end users act only through their role's policy. Limits follow the phase plan's suggested defaults, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None beyond the phase plan.
