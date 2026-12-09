# P7-01: Evaluation port and Ragas adapter

## 1. Goal

Add an evaluation port that scores rows on canonical metric names, and a Ragas adapter behind it ([P7 step 1](../phases/P7.md#1-evaluation-port-and-ragas-adapter)). The adapter judges with a provider and model the admin chooses from the workspace's configured providers, and embeds with the workspace's embedding plugins. Runs, datasets, and targets come in later steps. This step delivers scoring only, called from worker code.

## 2. Behavior

Sources:
- **The reference platform's Ragas integration** (`api/core/evaluation/frameworks/ragas/`, read in its code):
  - It pins Ragas 0.4.4 in an `evaluation` dependency group installed in its single API/worker image (`api/Dockerfile`: `uv sync --group evaluation`). `api` and `worker` run the same image and differ only by `MODE`, and Ragas is imported lazily inside functions.
  - It excludes Ragas' `diskcache` dependency because of a vulnerability.
  - It wraps the judge model as `InstructorBaseRagasLLM` (structured output through its own model runtime) and the embedding model as `BaseRagasEmbedding`.
  - It maps canonical names to `ragas.metrics.collections` classes, with the per-metric input fields shown in example 2.
  - It scores rows with bounded concurrency, a timeout per metric, and retries for transient provider errors only, and reports unsupported metrics and rows with missing context per row instead of failing the run.
- **Ragas 0.4.4** (read on PyPI and in its source at tag `v0.4.4`):
  - It is the latest release (2026-11-14). It requires `langchain`, `langchain-core`, `langchain-community`, `langchain_openai`, `instructor`, `datasets`, `openai`, and `diskcache`.
  - `InstructorBaseRagasLLM` has abstract `generate` and `agenerate(prompt, response_model)`.
  - `BaseRagasEmbedding` has abstract `embed_text` and `aembed_text`.
  - `Faithfulness(llm, name)` scores with `ascore(user_input, response, retrieved_contexts)` and returns `MetricResult.value`.
  - No way to adapt or translate the collections metrics' prompts was found.
- **Settled with the owner on 2026-12-09:**
  - Package as the reference platform does: one image, with Ragas imported only in worker code. This replaces "installed only in the worker image" in P7's decisions.
  - Keep Ragas' English judge prompts, and check them for real on Vietnamese, Chinese, and Japanese rows.
- **Judge calls go through our model plugins:** Pydantic AI's structured output (`output_type`) through `PluginCatalog.build_model` and the SSRF-safe outbound client. This is the same path chat uses.

### Normal path

1. **Scoring answer metrics**
   - *Input:* Worker code calls `EvaluationService.score(workspace_id, rows, metrics=["faithfulness", "answer_relevancy"], judge=ModelChoice("openai", "gpt-4o-mini"), embedding=ModelChoice("openai", "text-embedding-3-small"))`.
     - Each row has `question`, `answer`, `contexts` (list of strings), and an optional `expected_answer`.
   - *Result:*
     - Each row gets a `RowScore`: a value from 0 to 1 per metric, plus a list of per-metric problems.
     - Values keep the requested metric order.
     - The result also carries the judge's and the embedding model's token usage.
     - The rows are scored concurrently, up to `EVALUATION_MAX_CONCURRENCY` metric calls at once (operator setting, default 8).

2. **Canonical names and what each needs**

   | Canonical name | Ragas class | Needs from the row | Needs embedding |
   |---|---|---|---|
   | `faithfulness` | `Faithfulness` | question, answer, contexts | no |
   | `answer_relevancy` | `AnswerRelevancy` | question, answer | yes |
   | `answer_correctness` | `AnswerCorrectness` | question, answer, expected answer | yes |
   | `semantic_similarity` | `SemanticSimilarity` | answer, expected answer | yes (no judge) |
   | `context_precision` | `ContextPrecisionWithReference` | question, contexts, expected answer | no |
   | `context_recall` | `ContextRecall` | question, contexts, expected answer | no |
   | `context_relevance` | `ContextRelevance` | question, contexts | no |

   `EvaluationService.metrics()` lists these with their group (`answer` or `retrieval`) and their needs, for the Admin UI and the run checks in step 2.

3. **The judge and embedding wrappers**
   - *Result:*
     - The judge is a `RagasJudge(InstructorBaseRagasLLM)`. It runs the prompt through a Pydantic AI agent with `output_type=response_model` and temperature 0, built from the workspace's credentials for the chosen provider, and adds up the usage.
     - The embedding is a `RagasEmbedding(BaseRagasEmbedding)` that calls `EmbeddingService.embed_query` for every text, so evaluation texts never enter the knowledge document cache. Its usage is recorded as embeddings already are. An embedding failure gets the problem `embedding_failed`, handled like a judge failure.

4. **Live check on three languages**
   - *Input:* A handful of rows each in Vietnamese, Chinese, and Japanese, with English as a control, scored with the owner's OpenAI key. Each language has a faithful answer, an unfaithful one, and an off-topic one, run once by hand in the worker image. The script and its rows are not kept in the repository; the lasting evaluation set is built from the user guide (see P7 step 8).
   - *Result:* recorded in the PR and in `design/phases/P7.md`: the scores per row, and whether faithful answers score clearly above unfaithful ones in each language. If a language fails that check, it is noted and a prompt-translation step is proposed. Nothing in the code changes for it in this step.

### Edge cases and errors

5. **A row lacks what a metric needs**
   - *Input:* `context_recall` on a row without an expected answer, or `faithfulness` on a row whose contexts are empty.
   - *Result:* that metric is skipped for that row, with the problem `missing_expected_answer` or `missing_contexts`. The other metrics of the row still score, and no judge call is made with empty evidence.

6. **Unknown metric, or no embedding model when one is needed**
   - *Input:* `metrics=["bleu"]`, or `answer_relevancy` without an embedding choice.
   - *Result:* `InvalidEvaluationRequestError` before any call, naming the metric or the missing embedding model.

7. **The judge fails**
   - *Input:* The provider times out, rate-limits, or returns output that does not match the schema.
   - *Result:*
     - Timeouts, rate limits, and server errors are retried up to 3 times with backoff (1, 2, 4 s). A metric call is cut at `EVALUATION_METRIC_TIMEOUT_SECONDS` (default 120).
     - Other errors are not retried.
     - A metric that still fails gets the problem `judge_failed` with the model error's code (the same codes as chat errors), while the row's other metrics keep their values.
     - A non-finite score (Ragas returns NaN when, for example, no statements are found) gets `no_score`.
     - Some Ragas metrics (`ContextRelevance`) catch judge exceptions and return NaN. The wrappers record each failed call for the metric call in progress, so such a NaN is reported as `judge_failed` with its code, not as `no_score`.

8. **The API process never loads Ragas**
   - *Result:*
     - `ragas`, `langchain*`, and `instructor` are imported only by `adapters/evaluation/ragas/wrappers.py`. The scorer loads that module lazily when it scores.
     - Import-linter forbids importing them from anywhere else.
     - Ragas sends usage analytics unless `RAGAS_DO_NOT_TRACK` is `true`. The scorer sets it before loading Ragas, so a self-hosted install sends nothing.
     - A test builds the API app and checks that no `ragas` or `langchain` module is loaded.

## 3. Access and limits

- **Callers:** none from HTTP in this step. The service is called from worker code (and tests). Step 2 adds the runs that call it.
- **Data:** judge and embedding calls use only the workspace's own credentials. Rows never leave the workspace except to its chosen providers.
- **Operator settings:** `EVALUATION_MAX_CONCURRENCY` (default 8, ceiling for step 2's per-run setting) and `EVALUATION_METRIC_TIMEOUT_SECONDS` (default 120).
- **Dependencies:**
  - An `evaluation` group with `ragas==0.4.4` and the LangChain packages it needs, installed in the image. `diskcache` is excluded, as the reference platform does.
  - `uuid-utils` is relaxed to `>=0.14.1`, because `langsmith` (pulled in by LangChain) caps it below 1.0. We only use `uuid_utils.compat.uuid7`, and the reference platform runs 0.14.1.

## 4. Not in this step

- Tables, datasets, runs, progress, and result files (step 2).
- Running app or knowledge base targets (step 3).
- Comparison (step 4), generated datasets (step 5), tracing (step 6), and UI (step 7).
- DeepEval, agent metrics, and translated judge prompts.

## 5. Open questions

None. Packaging and language handling were settled with the owner on 2026-12-09.
