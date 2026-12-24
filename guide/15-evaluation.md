# Evaluation

Evaluation tells you how good an agent's answers are, in numbers. You give it a list of questions, it asks the agent every one of them, and another model (the **judge**) scores the answers. You can also compare two prompts or two models on the same questions before changing the agent your visitors use.

Open **Evaluation** in the sidebar.

## Preparing the questions

1. Open the **Question sets** tab and click **Download template**.
2. Fill in one question per row in the column `question`. In the column `expected_answer`, write the answer you want. It may stay empty, but then the scores that compare against it cannot be used. In the column `criteria`, you can write one sentence the answer to that question has to meet, for example "Mentions project X".
3. Click **Upload questions**, choose the file, and give the set a name.

Both `.xlsx` and `.csv` (UTF-8) work, up to 5 MB and 500 questions. Other columns are ignored.

You can also write questions here, without a file: click **New question set** and give it a name. Click a set to open it, then add, edit, or remove questions, or rename the set. Evaluations you already ran keep the questions they started with.

### Generating questions from documents

If you have documents but no questions yet, a model can write the first ones.

1. In the **Question sets** tab, click **Generate from documents**.
2. Name the set and choose the agent. Its knowledge bases are all chosen; leave out the ones you do not want, or choose only some documents. External knowledge bases cannot be used, because their passages are not stored here.
3. Choose the kinds of questions:
   - **One fact** asks for something a document states.
   - **A situation** has the person tell their situation first.
   - **Two things at once** asks two questions in one sentence.
   - **Not in the documents** stays close to the topic but has no answer there, to see whether the agent makes one up. Its expected answer says that the information is not available.
4. Choose how many questions, and the model that writes them. The line above the button says about how many calls that takes, with your own provider key: two per question, and at most three, because a question that fails its check is dropped and another passage is tried. A call the provider fails may be repeated.
5. Click **Generate**. Questions appear on the set's page as they are made. **Stop** keeps the ones it already has.

Read every question before you use the set. Open the line under a question to see the passage it was written from, then correct or remove what is wrong and click **Use this set**. Until then, no evaluation can use it. Generated questions are often easier than real ones, so add questions from conversations when you have them.

You may get fewer questions than you asked for when the documents are short or many questions fail the check.

### Taking questions from conversations

Questions people really asked tell you more than invented ones.

1. Open the agent, then **Conversations**, and open a conversation.
2. Under an answer, click **Add to question set**, then choose a set or name a new one.
3. Check the texts, then click **Save**. The expected answer starts as what the agent said: correct it if it is wrong.

An evaluation asks each question alone. If a question only makes sense after the one before it ("and the other one?"), rewrite it. Remove names and other private details people typed.

## Starting an evaluation

1. Click **New evaluation**, then choose the agent and the question set.
2. Decide whether the agent may use its tools. **Tools really run:** a tool that sends a message sends it, once for every question that leads to it. Tool calls that need approval are refused, because nobody is there to approve. With tools off, the agent still reads its knowledge.
3. Optionally try another prompt or another model. **Compare with another prompt or model** adds a second variant, so both answer the same questions. The agent itself does not change.
4. Choose the scores, write your own criteria, or both, then choose the judge model. Some scores also need an embedding model.
5. Read the cost line above **Start**: it says how many answers the agent gives and about how many times the judge is called. Both use your own provider keys. Then click **Start**.

Every question is asked in a new conversation, so one answer does not influence the next.

## What the scores mean

Scores run from 0 to 1, and higher is better.

| Score | What it asks | Needs |
|---|---|---|
| Faithfulness | Is everything in the answer supported by the knowledge found? | Judge |
| Relevance | Does the answer address the question? | Judge, embedding |
| Correctness | Does it state the same facts as the expected answer? | Judge, embedding, expected answer |
| Similarity | Is its meaning close to the expected answer? | Embedding, expected answer |
| Useful passages first | Are the passages that matter ranked above the others? | Judge, expected answer |
| Nothing missing | Does the knowledge found cover the expected answer? | Judge, expected answer |
| Passages on topic | Is the knowledge found about the question? | Judge |

Low scores for the knowledge found point at the documents or the search settings. A low score for the answer with good knowledge points at the prompt or the model.

A judge is a model too, and it makes mistakes. Use a strong one, above all for languages other than English, and read some answers yourself before trusting an average. Small differences between two variants, or differences on a few questions, may be chance.

## Your own criteria

Scores are general. A criterion says what matters for your agent, in one sentence: "Politely declines questions outside its scope", "Answers in at most three sentences". The judge says for every answer whether it passes or fails, and why.

- Under **Your own criteria**, write up to five that every answer has to meet.
- A question can also have one criterion of its own, in the question set. It is checked only for that question.

Criteria work alone, without any score. Each criterion on each answer is one judge call.

Write one thing per criterion, and write it so that two people would decide the same way. "Is good" gives random results. The judge sees the question, the answer, the expected answer, the names of the tools the agent used, and your criterion, but not the knowledge the agent found: use Faithfulness for that. A criterion that does not apply to a question passes, and the reason says so.

## Reading the result

The page shows the average of each score and, for two variants, how B did against A and on how many questions it was better, worse, or the same. For your own criteria, a second table shows how many answers passed and, for two variants, on how many questions only one of them passed. An answer the judge could not decide on is "not judged" and counts neither as a pass nor as a fail.

Under **Questions**, open a question to see the answers, the knowledge the agent found, the tools it used, the reason for each pass or fail, and why a score is missing. **Only questions that failed a criterion** hides the others.

- **Stop** ends a running evaluation and keeps the answers it already has.
- **Continue** answers the questions that are missing or failed. Finished answers are kept.
- **Download result** gives an Excel file with every answer, score, pass or fail, and reason.

## Common problems

- **"No score" with "the agent used no knowledge":** the agent answered without searching, so there is nothing to compare the answer with. Check that a knowledge base is attached to the agent.
- **"the judge failed":** the judge's provider refused or did not answer in time. Its quota or rate limit is the usual reason.
- **"Add credentials for the judge's provider first":** connect that provider on **Model providers**.
- **"The chosen documents have no passage that is long enough to ask about":** only finished, enabled documents are used, with the same property conditions as the agent's searches, and very short passages are skipped.
- **"Too many evaluations are running":** sets being generated count too. Wait for one to end, or stop one.
