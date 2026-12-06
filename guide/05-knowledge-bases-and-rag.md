# Knowledge Bases and RAG

Beso Harness lets you upload documents into **Knowledge Bases** so your chatbots answer using your own data and show numbered source citations under every answer.

## 1. Creating a Knowledge Base (3-Step Wizard)

1. Go to **Knowledge → Create** (you can also quick-create one from an App's Knowledge panel).
2. **Step 1 — Upload files:** Drag and drop files (default limit `15 MB` per file). Supported formats: `.txt`, `.md`, `.pdf`, `.docx`, `.html`, `.csv`, and `.xlsx`. You can also create an empty Knowledge Base and upload files later.
3. **Step 2 — Configure & Preview Chunks:**
   - **Chunk mode** (cannot be changed after creation):
     - **General:** Splits text into uniform chunks (default `500` characters, `50` overlap). Good for most guides and FAQs.
     - **Parent-child:** Splits into small **child** chunks (default `512` chars) for precise search matching, while returning the larger **parent** chunk (default `1024` chars, paragraph or full document) so the LLM has full context.
   - **Chunk preview:** Click preview to inspect the first 10 chunks before indexing.
   - **Document reader:**
     - **Built-in:** Works out of the box for all 7 formats (including clean text PDFs).
     - **Unstructured** or **Docling:** Available if you started their optional Docker profiles. Recommended for scanned PDFs without a text layer. An optional **Fallback to built-in reader** toggle is off by default.
   - **Embedding model:** Choose **OpenAI** or **OpenRouter** and a model (e.g., `text-embedding-3-small`), then click **Check** to verify the vector dimension. If you leave the embedding model empty, the Knowledge Base runs in **Full-text only** mode and marks documents with a `no_embedding_model` warning.
4. **Step 3 — Indexing:** Beso Harness processes documents in the background (`queued` → `parsing` → `chunking` → `embedding` → `ready`). The Embedding/Chunking card and Documents tab show live progress.

## 2. Managing Documents and Chunks

Open a Knowledge Base to switch between **Documents**, **Retrieval test**, and **Settings**:

- **Documents tab:** Shows each file's status, size, chunk count, warnings (e.g., legacy VNI/TCVN3 Vietnamese font warning), error messages (e.g., scanned PDF with no text layer), **Read access**, and an **Enabled** toggle.
  - Disabling a document or individual chunk hides it from search immediately without needing to re-embed.
  - Use **Re-index** if a document failed or was stranded in `queued`.
  - Click a document to inspect its chunks (in Parent-child mode, child chunks are indented under their parent) and toggle individual chunks on or off.
- **Changing the Embedding Model:** If you change the embedding model in **Settings**, all documents automatically return to `queued` and are re-indexed.

## 3. Retrieval Settings and Attaching to an App

### Per-Knowledge Base Settings
Under **Settings**, configure how this Knowledge Base searches:
- **Search method:** `Hybrid` (default), `Vector`, or `Full-text`.
- **Weights (in Hybrid mode):** Default `0.7` vector weight and `0.3` keyword weight.
- **Top K:** Number of chunks to return (default `4`, range `1`–`20`).
- **Score threshold:** Minimum similarity score (`0` to `1`, optional).

### Attaching to an App
Open an **App → Knowledge**:
1. Attach one or more Knowledge Bases from your workspace.
2. Set the app-level **Top K** (default `4`), **Score threshold** (optional), and **Show sources** (on by default).
   - Each attached Knowledge Base searches with its own settings, and the app merges and trims the combined results using the app's `Top K` and threshold.
3. **Citations in the Widget:** When **Show sources** is enabled, the widget displays the cited documents grouped by file under each answer, with numbered excerpts and page numbers.

## 4. Testing with the Retrieval Playground

Before testing in a live widget, use the **Retrieval test** tab inside any Knowledge Base:
1. Enter a question (supports Vietnamese, English, Chinese, and Japanese).
2. Tick one or more **Roles** to simulate who is asking (roles without access are marked).
3. View the search mode used, any warnings, and each matched chunk's combined score, vector/keyword sub-scores, document name, page number, and matched child chunks.

## 5. Connecting an External Knowledge API

If you already host an external RAG service, you can connect it instead of uploading files:
1. Go to **Knowledge → External connections** and add a connection with its **Endpoint URL**, **API key** (stored encrypted), **Timeout** (`1`–`60` s, default `10` s), and **Identity mode** (`id_and_roles` default, `none`, or `full`). Beso Harness probes the endpoint before saving.
2. Create an **External Knowledge Base** pointing to that connection and `knowledge_id`.
3. Attach it to apps and assign **Role access** just like any internal Knowledge Base. Beso Harness only calls the external service if the user's role is permitted to read that Knowledge Base.
