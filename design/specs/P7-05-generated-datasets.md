# P7-05: Generated datasets

**Status:** draft, waiting for the owner's approval.

## 1. Goal

Generate questions and expected answers from a knowledge base's documents into a dataset (step 2), which the admin reviews and edits before running it ([P7 step 5](../phases/P7.md#5-generated-datasets)). Writing questions by hand is the main cost of evaluating.

## 2. Behavior

Sources:
- **P7 decision (with the owner):** generate with Ragas' test set generation, then review.
- **Ragas 0.4.4** (read in its source, `ragas/testset/synthesizers/generate.py`):
  - `TestsetGenerator(llm: BaseRagasLLM, embedding_model: BaseRagasEmbeddings)` builds a knowledge graph from chunks (`generate_with_chunks`) and synthesizes single-hop and multi-hop queries for several personas.
  - It uses Ragas' older, LangChain-style model interfaces, not the `InstructorBaseRagasLLM` wrapper of step 1.
  - Its prompts can be adapted to another language with `adapt_prompts(language, llm)`.
- **Step 1's diagnosis:** Ragas' English prompts generate English questions from non-English text unless told otherwise. Generated questions must follow the language of their chunk.

### Normal path

1. **Start a generation**
   - *Input:* `POST /console/api/evaluation/datasets/generate` with:
     - `knowledge_base_id`, `name`, `size` (default 20, at most `max_dataset_rows`);
     - `generator` (provider and model), `embedding`;
     - optional `document_ids` to limit the source;
     - optional `language`: `auto` (the default: each question in the language of its chunk), `en`, `vi`, `zh`, or `ja`.
   - *Result:*
     - `202` with a dataset in status `generating` and `row_count` 0.
     - A task on the `evaluation` queue reads the base's enabled chunks, generates the rows, and saves them with `metadata`: `source_documents`, `source_chunks`, `query_type` (`single_hop` or `multi_hop`), and `generated: true`.
     - The dataset ends `ready`, or `failed` with an `error_code`.
   - Generation counts as an active run for the limit.

2. **Review and edit**
   - `PATCH /console/api/evaluation/datasets/{id}/rows/{row_id}` edits `query` and `expected_output`.
   - `POST /console/api/evaluation/datasets/{id}/rows` adds a row. `DELETE …/rows/{row_id}` removes one.
   - Uploaded datasets can be edited the same way.
   - An edited generated row keeps `generated: true` and gains `edited: true`.

3. **Run it**
   - A `ready` dataset is used like an uploaded one in step 2.
   - Starting a run on a `generating` dataset returns `422 dataset_not_ready`.

### Edge cases and errors

4. **A base with no indexed, enabled chunks:** `422 knowledge_empty`.
5. **Fewer usable chunks than needed:** the generator makes as many rows as it can, and `row_count` is less than `size`.
6. **Generator model fails:** the dataset ends `failed` with the model error code. Rows already generated are kept, and generation can be started again into a new dataset.
7. **Access:** generation reads every enabled document of the base, whatever roles may read it. Only owners and admins can generate, and the rows are visible only to them.

## 3. Access and limits

- Owners and admins.
- The size is capped by `max_dataset_rows`. Generation counts toward active runs.
- The generator spends the chosen provider's credentials. The estimate shows an approximate number of model calls: about 3 per row, plus a pass over the chunks.

## 4. Not in this step

- Generating from conversations or from uploaded files that are not in a knowledge base.
- Generating expected contexts (the template has no `expected_context` column, see step 2).

## 5. Open questions

- **How to generate.**
  - **(a) Ragas `TestsetGenerator`**, as P7 decided. It needs a second set of model wrappers on Ragas' LangChain-style interfaces: `BaseRagasLLM` over our provider plugins, or `langchain_openai.ChatOpenAI` built with our guarded HTTP client. It gives multi-hop questions and personas.
  - **(b) Our own single-hop generator**: one structured-output call per sampled chunk through step 1's judge wrapper ("write a question this excerpt answers, and its answer, in the excerpt's language"). It is simpler and controls the language, but it has no multi-hop questions.

  **Settled with the owner (2026-12-09):** try (a) first. Before coding, check the quality of (a)'s questions in Vietnamese, Chinese, and Japanese, with and without `adapt_prompts`. Fall back to (b) if the language check fails, and record the result in this spec.
