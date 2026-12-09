# P5-02: Load balancing and cooldown

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Spread calls for a model across its provider's enabled credentials, and rest a failing key for a while. ([P5 step 2](../phases/P5.md#2-load-balancing-and-cooldown)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis.

- Round robin with a Redis counter per (workspace, provider, model); keys in cooldown skipped.
- Cooldown after `rate_limit` 60 s, after `auth` or `unavailable` 10 s (admin-set per provider); stored in Redis with expiry.
- All keys resting: the call fails with the last error kind, which the fallback list (step 3) may handle.
- Each message records the credential name used; usage per credential is visible.

## 3. Access and limits

- Owners and admins configure. Values are suggested defaults under operator ceilings where they apply.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None.
