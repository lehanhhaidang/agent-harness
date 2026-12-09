# P5-03: Fallback models

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Let another model answer when the primary model fails for reasons a different model could fix. ([P5 step 3](../phases/P5.md#3-fallback-models)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis.

- Ordered fallback list per app, with an optional per-role override.
- Fail over on `unavailable`, `quota`, `rate_limit` (after all keys); never on `invalid_request` or `auth`.
- A run that already streamed text does not fail over mid-answer; the failover happens only before the first delta.
- The message stores the answering provider and model and whether a fallback was used; the Usage page counts fallbacks.

## 3. Access and limits

- Owners and admins configure. Values are suggested defaults under operator ceilings where they apply.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None (per app with per-role override, settled 2026-12-09).
