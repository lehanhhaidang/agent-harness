# 13. Evaluation

## What it does

Measures how good an agent's answers are. The agent answers a list of questions, and another model, the **judge**, scores the answers. Two prompts or two models can be compared on the same questions.

**One evaluation:** choose questions and an agent → see the estimated number of calls → run in the background → read averages, single answers, and the comparison.

| Part | Details |
|---|---|
| Questions | Upload `.xlsx` or `.csv`, write them, take them from real conversations, or generate them from documents |
| Answer scores | Faithfulness, answer relevancy, answer correctness, semantic similarity |
| Search scores | Context precision, context recall, context relevance |
| Own criteria | A plain sentence, judged as pass or fail with a reason |
| Results | Shown on the page, or downloaded as a spreadsheet |

Tools really run during an evaluation, unless they are turned off for it. Calls that need approval are refused, and workflows are never started.

**Not supported yet:** scoring live conversations, and sending traces to an outside service.

## Technology and techniques

| Need | What we use | Why |
|---|---|---|
| Scoring | Ragas 0.4.4 behind our own port, loaded only in the worker | The API stays light, and the library can be replaced |
| Judge | A model the admin chooses, through the workspace's providers | Its key and the outbound rules stay the usual ones |
| Fair comparison | Only questions that both variants answered are counted | One failure does not change the result |
| Own criteria | Pass or fail instead of a scale | Judges agree with themselves more often |
| Long runs | A few answers per task, then the next task | Chats are not blocked, and a stopped run can continue |
| Generated questions | One call writes a question, a second call checks it | Weak questions are dropped before a person sees them |
| Review | Generated questions must be accepted first | Models also write wrong questions and answers |
| Kept results | Questions, prompt, and model are copied at the start | Later edits do not change old results |

**What we measured:** in our test of 40 rows in four languages, `gpt-4o` separated right from wrong answers for all 20 questions, and `gpt-4o-mini` for 14 of 20. A strong judge matters more than the language.

## Where the code is

`api/services/evaluation/`, `api/adapters/evaluation/`, `api/tasks/evaluation.py`, `web/src/features/evaluation/`. User guide: [evaluation](../../guide/15-evaluation.md).

## Before you change it

### Must stay true

| Rule | Where it lives |
|---|---|
| The API never loads Ragas or LangChain | `api/.importlinter`, `test_scoring_library_isolation.py` |
| An evaluation copies its questions, prompt, model, and criteria when it starts | `services/evaluation/runs.py` |
| A judge that fails gives "not judged", never a low score | `adapters/evaluation/ragas/orchestration.py` |
| The number of calls is shown before anything is paid for | `evaluation-draft.ts` |
| Workflow tools never run, and calls that need approval are refused | `services/evaluation/agent_answers.py` |
| Generated questions cannot be used before a person accepts them | `services/evaluation/question_generation.py` |
| Answers and passages are given to the judge as data, never inside its instructions | `adapters/evaluation/` |

### What changes together

| When you | Also change |
|---|---|
| Add a score | `MetricName`, its description in `services/evaluation/contracts.py`, its fields in `orchestration.py`, its Ragas class in `wrappers.py`, the estimated calls, and the texts |
| Upgrade Ragas | Count the calls per score again, and score a few rows with a real model |
| Change the question file | The template, the reader, the result file, and the guide |
| Change how agents answer | Check that evaluations still answer without memory of earlier questions |

### Tests to run

```bash
# in api/
uv run pytest tests/unit/services/evaluation tests/unit/adapters/evaluation
uv run pytest tests/integration/controllers/test_evaluation.py tests/integration/controllers/test_question_generation.py   # needs Docker

# in web/
pnpm vitest run src/features/evaluation
```

These tests use fake judges. A check with a real model costs money, so agree on the number of calls first.

### Already considered

| Idea | Decision |
|---|---|
| Generating questions with Ragas | Refused. It makes about four calls per passage before the first question |
| Scales from 1 to 5 for own criteria | Refused. Pass or fail is steadier |
| A separate worker for evaluations | Not needed. Short tasks leave room for chats |
| Versions of question sets | Not needed. Old results keep their own copy |
| Sending traces to Langfuse | Put off |

## Sources

| Source | What we took |
|---|---|
| [Ragas](https://docs.ragas.io/) | The metrics |
| [promptfoo: LLM rubric](https://www.promptfoo.dev/docs/configuration/expected-outputs/model-graded/llm-rubric/) | A criterion written as a sentence |
| [Hamel Husain: pass or fail](https://hamel.dev/blog/posts/evals-faq/why-do-you-recommend-binary-passfail-evaluations-instead-of-1-5-ratings-likert-scales.html) | Pass or fail instead of a scale |
| [Giskard](https://legacy-docs.giskard.ai/en/stable/open_source/testset_generation/testset_generation/index.html) | Different kinds of generated questions |
| [Langfuse: datasets](https://langfuse.com/docs/evaluation/experiments/datasets) and LangSmith | Adding a question from a real conversation, and reviewing generated ones |
| [FRAMES](https://arxiv.org/pdf/2409.12941) | Why generated questions need a person's review |

**Our own choices:** writing questions directly from passages, because it takes far fewer model calls.
