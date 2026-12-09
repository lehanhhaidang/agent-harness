# P8-02: Injection classifier at more points

**Status:** skeleton, low priority. Revisit component 6 and research current tools before writing the full spec.

## 1. Goal

Run an injection classifier on questions, retrieved chunks, and tool results, with a chosen action per point. ([P8 step 2](../phases/P8.md#2-injection-classifier-at-more-points)).

## 2. Behavior (outline)

Sources: [component 6](../components/06-prompt-injection.md) and its sources.

- Points: question, chunk, tool result; actions: block, warn (flag in logs and traces), drop the chunk.
- Backends: an API extension or a model in P5's injection-check slot.

## 3. Access and limits

- Owners and admins configure per app; actions are admin policy, never hard-coded.

## 4. Not in this step

- See the phase plan.

## 5. Open questions

- Which open classifier to recommend; check current multilingual results.
