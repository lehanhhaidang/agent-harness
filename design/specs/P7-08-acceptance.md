# P7-08: Acceptance

**Status:** draft, waiting for the owner's approval.

## 1. Goal

Show that P7 is done: a real question set produces faithfulness and context recall scores, and two prompt versions and two models are compared ([P7 step 8](../phases/P7.md#8-acceptance)).

## 2. Behavior

Sources: P1's and P2's acceptance steps (an automated check, a manual walkthrough, then the roadmap update).

1. **Automated acceptance test** (`api/tests/integration/acceptance/test_p3_acceptance.py`), with a fake judge and a fake model:
   - It uploads a small dataset, runs it against an app role, and gets a result file with faithfulness and context recall.
   - Cancel and retry work.
   - A comparison of the published prompt and a draft uses each side's own prompt, and a comparison of two models uses each side's own model.
   - A knowledge base run as a role without access finds nothing.

2. **Manual acceptance on the guide app**, on the owner's stack with real models:
   - The guide knowledge base holds the current `guide/` pages.
   - The owner's English and Vietnamese question set (kept outside the repository) is uploaded as a dataset.
   - A run on the guide app's role gives faithfulness, answer correctness, context recall, and answer relevancy. The summary is recorded by language.
   - A comparison of two prompt versions, and of two models (for example a small and a larger one), is recorded.
   - The results decide whether a Vietnamese guide is needed: compare Vietnamese questions on an English-only base with an English and Vietnamese base.
   - A trace of a chat appears in Langfuse, if the owner has a Langfuse project.

3. **Records:** results go into `design/phases/P7.md` (acceptance section), and the roadmap, decision log, and `PROJECT.md` are updated.

## 3. Access and limits

- Same as the steps it checks.

## 4. Not in this step

- New behavior.

## 5. Open questions

- None.
