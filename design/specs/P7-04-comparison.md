# P7-04: Comparison

**Status:** draft, waiting for the owner's approval.

## 1. Goal

Run one dataset against two variants of an app role and show the results side by side per metric and per row ([P7 step 4](../phases/P7.md#4-comparison)):
- two prompt versions, including the unpublished draft; or
- one prompt with two models.

This answers "is my new prompt better?" and "is the cheaper model good enough?".

## 2. Behavior

Sources:
- **Component 2** promised prompt comparison. Comparing models was added with the owner (P7 decisions).
- **The reference platform** compares runs by listing them; it has no paired comparison. Langfuse and LangSmith compare experiment runs over the same dataset items side by side.
- **Our choice:** a comparison is two ordinary runs (step 2) linked by a `comparison_id`. Everything about runs (progress, cancel, retry, result file) works for each side.

### Normal path

1. **Start a comparison**
   - *Input:* `POST /console/api/evaluation/comparisons` with:
     - `dataset_id`;
     - `target = {kind: "app", id: A, role_id: R}`;
     - metrics, judge, embedding, optional pass conditions;
     - `variants`, for example `[{label: "Published", prompt: "published"}, {label: "New draft", prompt: "draft"}]`.
   - *Result:*
     - `202` with the comparison and its two runs, both `pending`.
     - Each run's `target_snapshot` holds its own prompt text and version (`draft` for the draft) and its model.
     - The draft text is copied at start, so editing the draft later does not change the run.

2. **Variants**
   - `prompt`: `"published"`, `"draft"`, or a version number from the role's history.
   - `model`: optional `{provider, model}`. Without it, the variant uses the role's effective model.
   - The two variants must differ in their prompt or their model.

3. **Side-by-side result**
   - *Input:* `GET /console/api/evaluation/comparisons/{id}`.
   - *Result:*
     - Both runs' status and counters.
     - Per metric: the mean of each side and the difference (B − A).
     - Pass rates when pass conditions are set.
     - Each side's target usage, so cost can be compared.
   - `GET /console/api/evaluation/comparisons/{id}/rows?filter=` returns each row with both answers and both scores. Filters: `all`, `changed_verdict`, `b_worse` (any metric lower by at least 0.2), and `b_better`.
   - `GET /console/api/evaluation/comparisons/{id}/result.xlsx` returns a sheet with the columns of both sides next to each other, and a summary sheet.

4. **List**
   - `GET /console/api/evaluation/comparisons?app_id=` lists comparisons, newest first.

### Edge cases and errors

5. **Two identical variants:** `422 variants_identical`.
6. **The role has no draft** when `prompt: "draft"` is asked: `422 no_draft`.
7. **Unknown version number:** `422 prompt_version_not_found`.
8. **Room for only one more run:** the active-run limit counts both runs. If only one fits, `429 too_many_evaluation_runs` and nothing is created.
9. **One side fails or is cancelled:** the comparison shows each side's status. Differences are computed over rows that are `done` on both sides, and `compared_rows` says how many.
10. **Knowledge base target:** `422 comparison_needs_app` in this step.

## 3. Access and limits

- Owners and admins.
- A comparison uses two active runs and spends judge and model calls on both sides. The estimate doubles them.

## 4. Not in this step

- Comparing more than two variants.
- Comparing knowledge base settings (chunking, search method).
- Comparing runs that were started separately. A later step could pair any two runs over the same dataset.

## 5. Open questions

- None.
