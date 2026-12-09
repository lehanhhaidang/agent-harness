# P8-04: Instruction hierarchy and expert prompt mode

**Status:** skeleton, low priority. Revisit component 6 and research current tools before writing the full spec.

## 1. Goal

State the order of authority in the default prompt and let admins edit it in an expert mode. ([P8 step 4](../phases/P8.md#4-instruction-hierarchy-and-expert-prompt-mode)).

## 2. Behavior (outline)

Sources: [component 6](../components/06-prompt-injection.md) and its sources.

- The default system wrapper states: system over user over documents and tools; documents and tool results are data.
- Expert mode shows and edits the wrapper per app; a reset restores it.

## 3. Access and limits

- Owners and admins configure per app; actions are admin policy, never hard-coded.

## 4. Not in this step

- See the phase plan.

## 5. Open questions

- None.
