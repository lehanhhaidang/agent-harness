# Knowledge Bases

A knowledge base is a set of documents a chatbot answers from. When someone asks a question, Agent Harness searches the knowledge bases attached to the agent, gives the best matching excerpts to the model, and the widget can show them as **Sources** under the answer.

Nobody can read a new knowledge base until you allow roles to (see "Who may read it" below).

## Creating a knowledge base

Open **Knowledge** and click **Create knowledge base**. The wizard has three steps.

1. **Upload:** drop files or click to choose them. Supported: PDF, DOCX, XLSX, CSV, TXT, Markdown, and HTML, up to 15 MB per file by default (the operator can raise it). You can also **Create an empty knowledge base** and upload later.
2. **Settings:**
   - **Chunking:** how documents are cut into pieces (chunks) for search. The mode cannot be changed later.
     - **General:** each chunk is searched and returned as it is (default 500 characters, 50 overlapping). Good for most guides and FAQs.
     - **Parent-child:** small child chunks are searched, and their larger parent (a paragraph or the whole document) is given to the model, so it gets more context.
     - **Chunk preview** shows how a chosen file will be cut. Nothing is saved.
   - **Reader:** what extracts the text. **Built-in** reads all supported types, including PDFs with selectable text. **Docling** and **Unstructured** read scanned PDFs with OCR, if the operator installed them; a reader shows "not installed" or "not answering" otherwise. **Use the built-in reader when the chosen one fails** is off by default.
   - **Embedding:** the provider and **Embedding model** (for example OpenAI `text-embedding-3-small`) used to search by meaning. With **None (keywords only)**, the base is searched by keywords only.
3. **Index:** documents are processed in the background. You can leave the page; a banner shows progress.

You can also quickly create an empty knowledge base from an agent's **Knowledge** page and fill it later.

## Documents

Open a knowledge base to see its **Documents**, **Settings**, and **Retrieval test** tabs.

On **Documents**:

- Each file shows its status, size, number of chunks, warnings, and **Who may read it**.
- **Enabled** off hides a document from answers at once, without re-indexing. Single chunks can be turned off the same way: click a document to see its chunks.
- **Re-index** processes a document again, for example after it failed.
- **Upload files** adds more documents.

Common warnings:

- "Text looks like an old Vietnamese font (TCVN3/VNI)": convert the file to Unicode and upload it again.
- "No embedding model: searched by keywords only": the base has no embedding model.
- A scanned PDF with no text layer fails with the built-in reader; use Docling or Unstructured.

## Settings

On **Settings** you can rename the base, change who may read it, and change the embedding model and search settings:

- **Search method:** **Hybrid (vector and keywords)** (default), **Vector**, or **Keywords**.
- **Vector weight (hybrid)**, **Top K**, and **Score threshold** (empty means no threshold). These apply when you test the base on its own; agents set their own top K and threshold.

Changing the embedding model or the chunking settings indexes every document again. Agent Harness asks you to confirm first.

## Who may read it

On **Settings**, **Who may read it** lists the agent roles that may get answers from this base. Roles belong to agents: `staff` in one agent and `staff` in another are different roles. A single document can be narrowed further to a subset of those roles. See [09-access-and-security.md](09-access-and-security.md).

## Using a knowledge base in an agent

Open the agent and choose **Knowledge**:

1. Add the knowledge bases the agent should search.
2. Set **Top K** (how many excerpts the model gets per question, 1 to 20, default 4) and an optional **Score threshold**.
3. **Show the sources under answers in the widget** is on by default.

Each base shows **Readable by:** with the agent's roles that may read it. If none can, it says so with a **Grant access →** link. Every question searches each base with the asker's roles; each base uses its own search method, and the agent keeps the best results overall.

## Testing search

The **Retrieval test** tab searches a knowledge base the way an end user would:

1. Enter a **Question** in any supported language (English, Vietnamese, Chinese, or Japanese).
2. Under **Search as**, tick the roles to test. Roles without access are marked "no access" and find nothing.
3. Click **Search**. Each result shows its score, its vector and keyword scores, the document, and the page.

Use it to check a role's access and to tune the search settings before trying the chat.

## External knowledge

If another service already holds your documents and follows the external retrieval contract, you can search it without uploading anything:

1. On **Knowledge**, open **External connections** and click **Add connection**. Enter the **Endpoint** (requests go to that address followed by `/retrieval`), the **API key** (stored encrypted), the **Timeout (seconds)**, and the **Identity sent**: what the service is told about who is asking (**User id and roles**, **Nothing**, or **User id, roles, and other claims (name, email)**). The endpoint is called once before saving.
2. Click **Connect external knowledge**, choose the connection, and enter the **Knowledge id** the service uses.
3. Attach it to agents and set who may read it, like any knowledge base. Agent Harness only asks the service when the user's role may read that base.
