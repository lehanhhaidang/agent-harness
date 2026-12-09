# P7-03: App and knowledge base targets, and pass conditions

**Status:** draft, waiting for the owner's approval.

## 1. Goal

Give step 2's runs real targets ([P7 step 3](../phases/P7.md#3-app-and-knowledge-base-targets)):
- An **app** row is answered by the app's chat pipeline as a chosen role. Answer metrics are scored against the answer, and retrieval metrics against the sources it found.
- A **knowledge base** row is a retrieval only, searched as chosen roles.
- **Pass conditions** turn metric values into a pass or fail per row and per run.

## 2. Behavior

Sources:
- **The reference platform:**
  - Apps and knowledge bases are separate targets.
  - A knowledge base run scores retrieval only.
  - Pass conditions ("judgment") are conditions on metric values combined with `and` or `or`. A condition whose metric has no value does not pass.
- **P7 decision:** evaluate as a role, so P1's access rules stay in force.
- **Our choices:**
  - An app row goes through the same prompt assembly as a chat (the role's prompt, `{{knowledge}}`, spotlighting, the model) through one shared function extracted from `ChatRunService._answer`. It creates no conversation, no message, and no stream event, so evaluation never appears in end users' histories.
  - The prompt version and model are pinned when the run starts.

### Normal path

1. **App target, as a role**
   - *Input:* Start body `target = {kind: "app", id: A, role_id: R}`, metrics `faithfulness`, `answer_relevancy`, and `context_recall`.
   - *Result:*
     - At start, `target_snapshot` stores the app id, the role name and id, the role's **published** prompt version number, and the effective provider and model.
     - Each row then runs the shared answer function with:
       - the pinned prompt version, rendered with `{{user.role}} = R`'s name and empty user claims;
       - retrieval through `retrieve_for_app` with `Requester(role_ids=(R,))`;
       - no history, and the pinned model.
     - The row stores `answer`, `contexts` (the retrieved chunk texts in order), `sources` (document name, page, score), `latency_ms`, and the target's token usage.
     - Retrieval metrics use the stored contexts.

2. **Knowledge base target, as roles**
   - *Input:* `target = {kind: "knowledge_base", id: K, role_ids: [R1, R2]}`, metrics `context_precision` and `context_recall`.
   - *Result:*
     - Each row searches K with its own search settings, the way the **Retrieval test** does, as R1 or R2. `answer` is empty and `contexts` are the found chunks.
     - `target_snapshot` stores the base's search settings and the role names.

3. **Pass conditions**
   - *Input:* Start body `pass_conditions = {combine: "all", conditions: [{metric: "faithfulness", op: ">=", value: 0.8}, {metric: "context_recall", op: ">=", value: 0.6}], min_pass_rate: 0.9}`.
   - *Result:*
     - Each `done` row gets `verdict` `pass` or `fail`, with a per-condition result.
     - The run summary has `passed_rows`, `judged_rows`, `pass_rate`, and `verdict`: `pass` when `pass_rate >= min_pass_rate`.
     - The result file gains `verdict` columns.
     - Operators are `>=`, `>`, `<=`, `<`, and `=`. `combine` is `all` (and) or `any` (or). `min_pass_rate` defaults to 1.0.

4. **Target usage**
   - *Result:* Model tokens spent answering app rows are added to the run summary as `target_usage`, and recorded in the app's usage statistics marked as evaluation, so the **Usage** page shows the app's full cost with evaluation apart from chat (settled with the owner on 2026-12-09).

### Edge cases and errors

5. **Role without a published prompt or model** at start: `422 target_not_ready` with the readiness code (`role_prompt_unpublished` or `model_missing`).
6. **Metric not available for the target:** answer metrics (`faithfulness`, `answer_relevancy`, `answer_correctness`, `semantic_similarity`) on a knowledge base target return `422 metric_not_for_target`.
7. **Role of another app**, or a knowledge base no chosen role may read: `422 role_not_for_target`, or `422 knowledge_not_readable` naming the base.
8. **The role is deleted or the prompt version disappears during a run:** the run ends `failed` with `target_not_found`. Rows not done can be retried after the role is fixed; they keep the pinned version.
9. **The app has no knowledge base:** rows still run. Retrieval metrics get `missing_contexts` as a problem, and faithfulness too.
10. **The model call fails for a row:** the row is `failed` with the chat error code (`model_unavailable`, `model_quota_exceeded`, …). Rate-limit errors are retried like judge calls in step 1.
11. **Bad pass condition:** an unknown metric, a metric not in the run's metrics, a value outside 0–1, or an unknown operator returns `422 invalid_pass_condition`.

## 3. Access and limits

- Same callers as step 2 (owners and admins).
- The role chosen decides what knowledge rows may use; no other access applies.
- An app run spends the app's provider credentials as well as the judge's. The estimate (step 2) adds one model call per row for app targets.

## 4. Not in this step

- Multi-turn rows (conversation history), signed-in user claims (`{{user.name}}` and others) for evaluation rows, and tool calls (P5).

## 5. Open questions

- None. Evaluation tokens appear in the app's **Usage** page, marked as evaluation (settled 2026-12-09).
