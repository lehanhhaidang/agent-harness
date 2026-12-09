# P8-03: Chunk scanning at ingestion

**Status:** skeleton, low priority. Revisit component 6 and research current tools before writing the full spec.

## 1. Goal

Scan chunks once at ingestion and flag suspicious ones for admin review. ([P8 step 3](../phases/P8.md#3-chunk-scanning-at-ingestion)).

## 2. Behavior (outline)

Sources: [component 6](../components/06-prompt-injection.md) and its sources.

- Flagged chunks are excluded from search until an admin approves them (or included with a warning, per knowledge base setting).
- A review queue lists flagged chunks with the reason.

## 3. Access and limits

- Owners and admins configure per app; actions are admin policy, never hard-coded.

## 4. Not in this step

- See the phase plan.

## 5. Open questions

- Default for flagged chunks: excluded or included with a warning.
