# P8-01: Moderation plugins and input and output checks

**Status:** skeleton, low priority. Revisit component 6 and research current tools before writing the full spec.

## 1. Goal

Check questions and answers with moderation plugins, and block or replace flagged content. ([P8 step 1](../phases/P8.md#1-moderation-plugins-and-input-and-output-checks)).

## 2. Behavior (outline)

Sources: [component 6](../components/06-prompt-injection.md) and its sources.

- Plugins: keyword list (per app), OpenAI Moderation, API extension (admin endpoint, signed request).
- Input flagged: preset answer, nothing sent to the model. Output flagged: the buffered segment is replaced and the stream ends with the preset text.
- Output checks run on buffered segments (size set by the admin) before they are sent.

## 3. Access and limits

- Owners and admins configure per app; actions are admin policy, never hard-coded.

## 4. Not in this step

- See the phase plan.

## 5. Open questions

- Segment size and latency budget for output checks.
