# P6-07: Fair queues

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Keep one workspace's heavy tasks from delaying others. ([P6 step 7](../phases/P6.md#7-fair-queues)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis.

- Per-workspace caps on running ingestion, evaluation, and background tasks (two-tier).
- A task starting while its workspace is at its cap requeues itself with a short delay instead of running.
- Metrics per workspace: queued, running, waiting.

## 3. Access and limits

- Operator sets ceilings; workspace values within them.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None.
