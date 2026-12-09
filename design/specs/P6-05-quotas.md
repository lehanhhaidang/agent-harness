# P6-05: Quotas

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Limit what each workspace may use, set by the operator, and refuse clearly when a quota is reached. ([P6 step 5](../phases/P6.md#5-quotas)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis.

- Quotas: storage MB, documents, knowledge bases, apps, tokens per month (chat, embedding, evaluation).
- Checks: upload (storage, documents), create (apps, knowledge bases), chat and embedding (monthly tokens).
- Over quota: `quota_exceeded` with the quota name, limit, and usage; chat end users see a neutral 'unavailable' message, admins see the reason.
- Workspace page shows usage against quotas; empty quota means unlimited.

## 3. Access and limits

- Defaults from the environment; per-workspace values with the superadmin layer later; owners and admins see their usage.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None (stop at once by default, configurable overage percentage; settled 2026-12-09).
