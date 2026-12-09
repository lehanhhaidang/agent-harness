# P5-04: Default models and auxiliary slots

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Set workspace default models per type and models for auxiliary jobs, so new apps and internal jobs work without choosing a model each time. ([P5 step 4](../phases/P5.md#4-default-models-and-auxiliary-slots)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis.

- Defaults per type: chat, embedding, rerank.
- Slots: conversation titles, query rewriting, evaluation judge, injection checks; empty slot uses the chat default.
- A new app without a model uses the chat default; readiness shows 'uses workspace default'.

## 3. Access and limits

- Owners and admins configure. Values are suggested defaults under operator ceilings where they apply.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None.
