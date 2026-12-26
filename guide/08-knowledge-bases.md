# Knowledge Bases

A knowledge base is a set of documents a chatbot answers from. When someone asks a question, Agent Harness searches the knowledge bases attached to the agent, gives the best matching excerpts to the model, and the widget can show them as **Sources** under the answer.

Everyone who can chat with an agent can read every knowledge base attached to it (see "Who may read it" below).

## Creating a knowledge base

Open **Knowledge** and click **Create knowledge base**. The wizard has three steps.

1. **Upload:** drop files or click to choose them. Supported: PDF, DOCX, XLSX, CSV, TXT, Markdown, and HTML, up to 100 MB per file by default (an admin can set a lower limit). DOCX and XLSX files are compressed, so they also have a limit on what they unpack to: 200 MB in all, with at most 20 MB of text and formatting in a DOCX and 50 MB in an XLSX. Split a larger file. You can also **Create an empty knowledge base** and upload later.
2. **Settings:**
   - **Chunking:** how documents are cut into pieces (chunks) for search. You can change it later on **Settings**, which indexes every document again.
     - **General:** each chunk is searched and returned as it is (default 500 characters, 50 overlapping). Good for most guides and FAQs.
     - **Parent-child:** small child chunks are searched, and their larger parent (a paragraph or the whole document) is given to the model, so it gets more context.
     - **Chunk preview** shows how a chosen file will be cut. Nothing is saved.
   - **Reader:** what extracts the text. **Built-in** reads all supported types, including PDFs with selectable text. **Docling** and **Unstructured** read scanned PDFs with OCR, if the operator installed them; a reader shows "not installed" or "not answering" otherwise. **Use the built-in reader when the chosen one fails** is off by default.
   - **Embedding:** the provider and **Embedding model** (for example OpenAI `text-embedding-3-small`) used to search by meaning. It starts with the workspace's default embedding model (see [02-model-providers.md](02-model-providers.md)). With **None (keywords only)**, only the exact words of the question are found: a question in other words, or in another language than the documents, finds little or nothing.
3. **Index:** documents are processed in the background. You can leave the page; a banner shows progress.

You can also quickly create an empty knowledge base from an agent's **Knowledge** page and fill it later. It starts with the same embedding model.

## Documents

Open a knowledge base to see its **Documents**, **Settings**, and **Retrieval test** tabs.

On **Documents**:

- Each file shows its status, size, number of chunks, and warnings.
- **Enabled** off hides a document from answers at once, without re-indexing. Single chunks can be turned off the same way: click a document to see its chunks.
- **Re-index** processes a document again, for example after it failed.
- **Upload files** adds more documents. A file with the same name does not replace the old one: both are searched. To replace a document, delete the old one or turn off **Enabled** on it.

Common warnings:

- "Text looks like an old Vietnamese font (TCVN3/VNI)": convert the file to Unicode and upload it again.
- "No embedding model: searched by keywords only": the base has no embedding model.
- A scanned PDF with no text layer fails with the built-in reader; use Docling or Unstructured.

## Settings

On **Settings** you can rename the base and change its chunking (including the mode), reader, and embedding model. How a base is searched is set on each agent (see "Using a knowledge base in an agent" below).

Changing the chunking, reader, or embedding model indexes every document again. Agent Harness asks you to confirm first.

## Document properties

Properties let an agent search only some of the documents, for example the policies that are still valid.

1. On **Settings**, under **Document properties**, add fields. Each has a name (lower-case letters, digits, and underscores, such as `effective_to`) and a type: **Text**, **Number**, or **Date**. A base has at most 20.
2. On **Documents**, click **Properties** on a document to fill in its values, or select several documents to change them together. Nothing is indexed again.
3. In the agent's **Knowledge** page, click **Conditions** next to the base. Every search of this agent then finds only documents that match all conditions. For example: `status` **is** `active`, and `effective_to` **is at least / on or after** the day of the search.

Good to know:

- A document without a value does not match a condition, also not **is not**, unless you tick **Also accept documents without a value**.
- Text is compared exactly, including upper and lower case. The day of the search is the date in UTC.
- An agent with the `search_knowledge` tool sees the fields and up to 20 values in use for each text field, and can narrow a search itself. It can never widen the conditions you set.
- Removing a field deletes its values from the documents. A field that an agent has a condition on cannot be removed.
- The type of a saved field cannot be changed: remove the field and add it again.
- External knowledge bases have no properties.

## Knowledge graph

Search finds passages that look like the question. In contracts, terms, and policies the answer often sits in a passage that looks nothing like it: clause 5 is limited by clause 12, which points to an annex in another file. A knowledge graph records such links.

It is off by default. To use it, open **Settings** of the knowledge base, choose a **Provider** and **Model** under **Knowledge graph**, and click **Turn on**. The base needs an embedding model.

- **Cost:** the model reads every passage once, about one call per passage, plus a few calls to merge what it finds. The number is shown before you confirm. A small, cheap model is usually enough. Searching the graph makes no extra model calls.
- **What to look for** tells the model which kinds of things matter in your documents, for example parties, clauses, and deadlines. Empty uses a general list.
- **Progress:** documents are read one at a time in the background. New and re-indexed documents are read automatically while the graph is on, and passages that did not change are not paid for again. A document that failed waits until you click **Build again**.
- **Changing the model or the instructions** leaves the documents already read as they are, marked outdated. Click **Build again** to read them with the new ones.
- **Turning it off** stops reading and using the graph, but keeps it for when you turn it on again.

Agents and workflows that use the base need no change: next to the usual excerpts the model gets the relations about the question and the passages that state them, at most as many as **Top K**. The **Retrieval test** tab marks what came from the graph.

## Who may read it

A knowledge base is read by the agents it is attached to, and by everyone who can chat with those agents. Keep internal documents in their own knowledge base and attach it only to an agent that only staff can reach. There is no setting on the base itself for who may read it. See [09-access-and-security.md](09-access-and-security.md).

## Using a knowledge base in an agent

Open the agent and choose **Knowledge**:

1. Add the knowledge bases the agent should search.
2. Choose the **Search method**: **Hybrid (vector and keywords)** (default), **Vector**, or **Keywords**. A base without an embedding model is always searched by keywords.
3. Set **Top K** (how many excerpts the model gets per question, 1 to 20, default 4) and an optional **Score threshold**.
4. **Show the sources under answers in the widget** is on by default. A number such as [1] after a statement opens the excerpt it comes from, and one line under the answer lists the documents. Only sources the answer cites are shown, so a greeting shows none. How well an answer is cited depends on the model.

Telegram and Discord show no sources unless you turn on **Show the cited sources** in the settings of that deployment.

Every question searches each attached base, and the agent keeps the best results overall.

## Testing search

The **Retrieval test** tab searches a knowledge base the way an end user would:

1. Enter a **Question** in any supported language (English, Vietnamese, Chinese, or Japanese).
2. Click **Search**. Each result shows its score, its vector and keyword scores, the document, and the page.

Add **Conditions** to try them before setting them on an agent. Use it to tune the search settings before trying the chat.

## Using a knowledge base from your own server

There is no separate API for a knowledge base. Attach the base to an agent, add an **API** deployment, and send the question to the agent: the reply holds the answer and, in `sources`, the documents it cites. See [07-server-api.md](07-server-api.md). Each question uses the agent's model once or more. Documents are uploaded in the Admin UI.

## External knowledge

If another service already holds your documents and follows the external retrieval contract, you can search it without uploading anything:

1. On **Knowledge**, open **External connections** and click **Add connection**. Enter the **Endpoint** (requests go to that address followed by `/retrieval`), the **API key** (stored encrypted), the **Timeout (seconds)**, and the **Identity sent**: what the service is told about who is asking (**User id**, **Nothing**, or **User id and other claims (name, email)**). The endpoint is called once before saving.
2. Click **Connect external knowledge**, choose the connection, and enter the **Knowledge id** the service uses.
3. Attach it to agents like any knowledge base.
