# P7-07: Evaluation Admin UI

**Status:** draft, waiting for the owner's approval.

## 1. Goal

Make steps 2–6 usable from the Admin UI: datasets, runs, results, comparison, generation, and the app's tracing settings ([P7 step 7](../phases/P7.md#7-admin-ui)). The layout follows the app shell from P2 step 8.

## 2. Behavior

Sources:
- **The UI analysis** (P2 step 8): every app section lives in the app's own menu, settings save on their own, and a checklist-style status shows what blocks progress.
- **The reference platform's evaluation pages:** a run list with status and progress, a run detail with per-row metrics, and a template download.

### Pages

1. **Workspace menu: Evaluation → Datasets.** This is a new entry in the sidebar.
   - A list of datasets: name, rows, source (uploaded or generated), status, and updated date.
   - Buttons: **Download template**, **Upload dataset** (name and file), and **Generate from knowledge base** (base, size, generator model, embedding model, language).
   - A dataset page shows a table of rows with inline editing, add, and delete, plus **Export**.
   - A generated row shows its source documents.

2. **App menu: Evaluation.** This is a new section after **Usage**.
   - **New run:** choose the dataset, the role, the metrics (grouped as answer and retrieval, each with what it needs), the judge model, and the embedding model (shown only when a chosen metric needs one).
   - Optional pass conditions: metric, operator, and value rows; all or any; and a minimum pass rate.
   - **Estimate** shows rows and model calls before **Start**.
   - The form prefills from the app's latest run.
   - **Runs list:** status, progress bar, dataset, role, prompt version, model, the mean of each metric, the verdict, and the date. Actions: **Cancel**, **Retry failed rows**, and **Download results**.
   - **Run page:** a summary (per-metric mean and minimum, pass rate, judge and target usage) and a table of rows. Rows can be filtered by status, verdict, and any metadata column (for example `language`). A row opens its question, expected answer, answer, sources, scores, and problems.
   - **Compare:** choose two variants (prompt published, draft, or a version; an optional model). The comparison page shows the per-metric means of A and B with the difference, and a row table filtered by changed verdict, B worse, or B better.

3. **Knowledge base: Evaluation tab.** The same run list and run form, limited to retrieval metrics and with roles as checkboxes.

4. **App menu: Settings → Tracing.**
   - Provider Langfuse, public key, secret key (masked), host, and **Enabled**.
   - **Test** checks the keys. A note says what data is sent.

5. **Workspace: Evaluation limits** are on the Evaluation page header, for owners and admins. They show the value in force and the operator ceiling, like deployment limits.

### States and messages

6. While a run is `pending` or `running`, its page polls every 3 seconds and shows the progress.
7. Every error code from steps 2–6 has a message in English and Vietnamese, for example `too_many_evaluation_runs` ("3 evaluations are already running. Wait for one to finish or cancel it.") and `missing_expected_output`.
8. Metrics known to be unreliable for a language get a hint:
   - Answer relevancy, for questions that are not in English, until its prompt is fixed.
   - Answer correctness with a small judge model.

   The hint text is in section 5.

## 3. Access and limits

- Owners and admins. Members never see evaluation pages.

## 4. Not in this step

- Charts over time across runs.
- Scheduled runs.

## 5. Open questions

- None. The reliability hints (point 8) are gentle and never block: a short line next to the metric, and next to the judge model choice when it is a small model (settled 2026-12-09). The exact wording is written during coding, in English and Vietnamese.
