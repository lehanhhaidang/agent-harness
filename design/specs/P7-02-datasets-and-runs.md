# P7-02: Datasets and runs

**Status:** draft, waiting for the owner's approval.

## 1. Goal

Let an admin upload a question set (a **dataset**) and start an evaluation **run** over it in the background, with progress, cancel, retrying failed rows, limits, and a result file ([P7 step 2](../phases/P7.md#2-datasets-and-runs)). A run answers each row through an **evaluation target** port and scores it with step 1's `EvaluationService`. This step ships the port with a fake target for tests. Step 3 adds the real app and knowledge base targets.

## 2. Behavior

Sources:
- **The reference platform** (read in its code: `models/evaluation.py`, `services/evaluation_service.py`, `tasks/evaluation_task.py`):
  - Its tables are configurations, runs, and run items (one row per dataset row, holding the answer, metrics, error, and status).
  - A run snapshots its configuration.
  - Statuses are `pending`, `running`, `completed`, `failed`, and `cancelled`.
  - It counts the workspace's active runs under a row lock before starting a new one.
  - Its dataset limit defaults to 500 rows.
  - The template has the columns `query` and `expected_output`.
  - Cancel is cooperative: the run is marked cancelled, and the task checks between rows.
  - A heartbeat lease (`execution_token`, `heartbeat_at`) stops a redelivered task from running twice and lets a dead run be taken over.
  - Retry keeps completed rows.
- **Celery with Redis.** A task that is not acknowledged within the broker's visibility timeout (one hour by default) is delivered again while it may still be running. That is why a long run needs the lease. Our Celery settings acknowledge late and requeue on worker loss.
- **Settled with the owner (2026-12-09):**
  - Runs use their own `evaluation` queue and worker, so they never take chat capacity.
  - Datasets are stored in the database and reused across runs. The reference platform has no dataset entity; Langfuse and LangSmith store datasets as items. Comparison (step 4) and generated datasets (step 5) need this.
  - Template columns are `query` and `expected_output`. Any other column is kept as row metadata and appears in the result file.
- **Our choices:**
  - The task receives only the run id (backend rule: tasks receive identifiers).
  - The result file is built on demand from the run's rows, not stored.
  - There is no separate configuration table: a run holds its configuration, and the Admin UI prefills from the target's latest run. This drops "evaluation configurations" from P7's step 2 list.

### Data

- `evaluation_datasets`: `workspace_id`, `name` (unique in the workspace), `description`, `row_count`, `created_by`, timestamps.
- `evaluation_dataset_rows`: `dataset_id`, `position`, `query`, `expected_output` (nullable), and `metadata` (JSON object: other columns, in file order).
- `evaluation_runs`:
  - `workspace_id`.
  - `dataset_id` (nullable: set to null when the dataset is deleted) and `dataset_name`.
  - `target_kind` (`app` or `knowledge_base`), `target_id` (nullable: set to null when the target is deleted), and `target_snapshot` (JSON, filled by step 3).
  - `config` (JSON: metrics, judge, embedding, parallel rows, pass conditions from step 3).
  - `status`, `total_rows`, `done_rows`, `failed_rows`, and `summary` (JSON: mean, minimum, and count per metric, and judge usage).
  - `error_code`, `lease_token`, `heartbeat_at`, `created_by`, `started_at`, `finished_at`.
- `evaluation_run_rows`:
  - `run_id`, `position`, and copies of `query`, `expected_output`, and `metadata`.
  - `status` (`pending`, `done`, or `failed`).
  - `answer`, `contexts` (JSON list), `scores` (JSON), `problems` (JSON), `error_code`, `latency_ms`, and timestamps.
- `workspace_evaluation_limits`: one row per workspace, like `workspace_upload_limits`. If absent, suggested defaults apply.

### Normal path

1. **Download the template**
   - *Input:* `GET /console/api/evaluation/template.xlsx`.
   - *Result:*
     - A workbook with a `questions` sheet with the header `query | expected_output` and no data rows.
     - An `instructions` sheet explains the columns. Extra columns are allowed.

2. **Upload a dataset**
   - *Input:* `POST /console/api/evaluation/datasets` (multipart: `name`, `file`), with a valid `.xlsx` of 36 rows and the columns `id, language, type, query, expected_output, source`.
   - *Result:*
     - `201` with the dataset: `row_count = 36` and `columns = ["query", "expected_output", "id", "language", "type", "source"]`.
     - Rows are read from the first sheet. Fully empty rows are skipped. Cells are trimmed and kept as text.
     - The file goes through the existing upload checks (size, type, content) and is not kept after parsing.

3. **List, read, rename, delete, export a dataset**
   - `GET /console/api/evaluation/datasets` lists datasets, newest first.
   - `GET /console/api/evaluation/datasets/{id}/rows?offset=&limit=` reads rows, 50 by default and at most 200.
   - `PATCH /console/api/evaluation/datasets/{id}` sets `name` and `description`.
   - `DELETE /console/api/evaluation/datasets/{id}` deletes the dataset. Runs keep their copied rows and their `dataset_name`.
   - `GET /console/api/evaluation/datasets/{id}/export.xlsx` downloads the rows in the template's layout, with the extra columns included.

4. **Estimate, then start a run**
   - *Input:* `POST /console/api/evaluation/runs/estimate`, then `POST /console/api/evaluation/runs`. Both take the same body:
     - `dataset_id`;
     - `target` (`{kind, id, …}`; the target's options are defined in step 3);
     - `metrics`, `judge`, `embedding`;
     - optional `parallel_rows`.
   - *Result of the estimate:* `200` with `rows`, `metric_calls` (rows × metrics that call the judge or the embedder), and `parallel_rows` in force. Nothing is created.
   - *Result of the start:*
     - `202` with the run in `pending` status. Its rows are copied from the dataset, so later dataset edits do not change the run.
     - One task `evaluation.run(run_id)` is queued on the `evaluation` queue.

5. **The run executes**
   - *Result:*
     - The task takes the lease and sets `running`, `started_at`, `lease_token`, and `heartbeat_at`.
     - It works through `pending` rows in position order, up to `parallel_rows` at a time. For each row it:
       1. asks the target for an answer and the contexts it used;
       2. scores the row through `EvaluationService.score`;
       3. saves the row as `done` with its scores and problems, or `failed` with an `error_code`;
       4. updates the run's counters and its heartbeat.
     - When no `pending` row is left, the run computes its `summary` and ends `completed`, even if some rows failed.

6. **Follow progress**
   - `GET /console/api/evaluation/runs?target_kind=&target_id=` lists runs, newest first.
   - `GET /console/api/evaluation/runs/{id}` returns the status, counters, summary, and error.
   - `GET /console/api/evaluation/runs/{id}/rows?status=&offset=&limit=` returns the rows.
   - The Admin UI polls the run while it is `pending` or `running`.

7. **Cancel**
   - *Input:* `POST /console/api/evaluation/runs/{id}/cancel` while `pending` or `running`.
   - *Result:*
     - `200`. The status becomes `cancelled` and `finished_at` is set, then the Celery task is revoked without killing it.
     - The task checks the status before each row and stops. A row already in progress may finish and is kept.
     - Finished rows and the result file stay available.

8. **Retry failed rows**
   - *Input:* `POST /console/api/evaluation/runs/{id}/retry` on a `completed`, `failed`, or `cancelled` run that has `failed` or `pending` rows.
   - *Result:*
     - `202`. Those rows return to `pending` with their errors cleared, and the run returns to `pending` and is queued again.
     - The run keeps its configuration and target snapshot, and `done` rows are not run again. The active-run limit applies.

9. **Result file**
   - *Input:* `GET /console/api/evaluation/runs/{id}/result.xlsx`, in any status.
   - *Result:* a workbook with two sheets:
     - `rows`: `position`, `query`, `expected_output`, the extra columns, `status`, `answer`, `contexts` (joined by blank lines), one column per metric, `problems`, and `error`.
     - `summary`: the run's configuration and the per-metric mean, minimum, and count.

10. **Limits**
    - `GET /console/api/evaluation/limits` and `PUT /console/api/evaluation/limits` handle `max_dataset_rows`, `max_active_runs`, and `max_parallel_rows`.
    - The response shows the saved value, the operator ceiling, and the value in force, as the rate limits do.
    - Suggested defaults: 500, 3, and 5. Operator ceilings are set with `EVALUATION_CEILING_MAX_DATASET_ROWS`, `EVALUATION_CEILING_MAX_ACTIVE_RUNS`, and `EVALUATION_CEILING_MAX_PARALLEL_ROWS`.

### Edge cases and errors

11. **Bad dataset files.** Each error returns `422 invalid_dataset` with `detail` naming the first problems, at most 10 rows:
    - no `query` column;
    - an empty `query` in a row;
    - duplicate column names;
    - more than 50 columns;
    - a cell over 8,000 characters;
    - more rows than `max_dataset_rows` in force;
    - no data rows.

    A non-xlsx file gets the existing upload errors (`file_type_not_allowed`, `file_content_mismatch`). The name must be unique in the workspace, or `409 dataset_name_taken`.

12. **A start that cannot run.** Each returns `422` before anything is created:
    - the request errors from step 1 (`unknown_metric`, `judge_not_configured`, `embedding_required`, `embedding_not_ready`);
    - `dataset_empty`;
    - `target_not_found`;
    - `missing_expected_output` (a chosen metric needs `expected_output` and some rows lack it; `detail` lists the first row positions);
    - a `parallel_rows` value above the value in force is clamped, not refused.

13. **Too many active runs.** The workspace already has `max_active_runs` runs in `pending` or `running`: `429 too_many_evaluation_runs`. The count is taken under a lock on the workspace row, so two starts cannot both pass.

14. **A duplicate or late delivery of the task**
    - If the run is `running` with a heartbeat younger than 2 minutes and another token, the task logs and exits.
    - If the heartbeat is older, the task takes the lease over and continues with the `pending` rows.
    - If the run is `cancelled` or `completed`, the task exits.
    - A row is saved only while the task still holds the lease, so two tasks never both write a row.

15. **Row failures**
    - The target or scoring fails for one row: the row is `failed` with an `error_code` (the target's code, or `scoring_failed`), and the run continues.
    - Per-metric problems from step 1 (`missing_contexts`, `judge_failed`, and others) do not fail the row. They are stored in `problems`.

16. **Run-level failure.** The target disappears, or the judge provider loses its credentials during the run: the run ends `failed` with `error_code` (`target_not_found` or `judge_not_configured`). Rows not yet done stay `pending` and can be retried.

17. **Not found and scope.** Datasets and runs of another workspace return `404`. Members (chat-only accounts) get `403`.

## 3. Access and limits

- **Callers:** owners and admins of the workspace (`AdminDep`). Members cannot use evaluation.
- **Limits:**
  - per workspace: rows per dataset (500), active runs (3), and parallel rows per run (5), each under an operator ceiling;
  - per scoring call: metric calls at once (`EVALUATION_MAX_CONCURRENCY` from step 1);
  - the existing upload limit for the file.
- **Deployment:** a `worker-evaluation` compose service, from the same image, with `CELERY_QUEUES=evaluation` and `CELERY_CONCURRENCY=1` (operator setting `EVALUATION_WORKER_CONCURRENCY`). The chat worker keeps the `default` queue.
- **Usage:** judge usage is stored in the run summary. Target usage (chat tokens) is recorded by the target in step 3.

## 4. Not in this step

- The app and knowledge base targets, pass conditions (step 3), comparison (step 4), generated datasets and editing single rows (step 5), tracing (step 6), and the UI (step 7).
- Deleting runs, and keeping datasets by date. Runs are kept until a later step adds deletion.

## 5. Open questions

- None blocking. The owner should confirm two choices that differ from P7's plan:
  - no configuration table, because runs carry their configuration;
  - no `expected_context` column.
