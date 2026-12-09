# P5-05: Prompt order and knowledge placement

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Assemble every prompt static first so provider caches hit, and keep retrieved chunks out of the system prompt unless the admin placed them there. ([P5 step 5](../phases/P5.md#5-prompt-order-and-knowledge-placement)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis.

- Order: role prompt, tool definitions (fixed order by tool id), history, retrieved chunks with the question.
- Without `{{knowledge}}` in the prompt, chunks go into the user turn, still spotlighted; with `{{knowledge}}`, they stay where the admin put it and the prompt editor warns that this lowers cache hits.
- The prompt editor warns when a prompt uses per-request variables (`{{user.*}}`) early in the text.

## 3. Access and limits

- Owners and admins configure. Values are suggested defaults under operator ceilings where they apply.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None (settled 2026-12-09: chunks in the user turn before the question; `{{knowledge}}` kept with a warning).
