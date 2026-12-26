# 5. Knowledge and RAG

## What it does

An admin uploads documents to a **knowledge base**. When someone asks a question, the system finds the relevant passages, gives them to the model, and shows the sources the answer cites. Agents, workflows, and the retrieval test use the same search.

**Adding documents:** upload → read text → clean → split → embed → store. It runs in the background, shows progress, and can be stopped.

**Answering:** question → rewrite if it is a follow-up → search by meaning and by keywords → combine → keep the best passages → answer with numbered sources such as `[1]`.

| Feature | Details |
|---|---|
| File types | PDF, DOCX, XLSX, CSV, TXT, Markdown, HTML; up to 100 MB by default |
| Splitting | General (500 characters, 50 overlap) or parent-child (search small pieces, return the larger one) |
| Search mode | Automatic before every answer, or the agent decides when to search |
| Document properties | Search only some documents, for example `status = active` |
| Knowledge graph | Finds relations between clauses and documents; off by default because building it costs model calls |
| External knowledge | Ask another retrieval service over HTTP |

**Who can read it:** everyone who can chat with an agent can read every knowledge base attached to it.

**Not supported yet:** PowerPoint files, and syncing from Notion, Drive, or websites. The knowledge graph may keep two entities that differ only in letter case.

## Technology and techniques

### Adding documents

| Need | What we use | Why |
|---|---|---|
| Reading files | `pypdfium2`, `python-docx`, `openpyxl`, `beautifulsoup4`, `charset-normalizer` | Light, and runs inside the worker |
| Scanned pages (OCR) | Docling or Unstructured, as optional containers | Very large images (7.8 GB and 31.9 GB), so nobody is forced to install them |
| Cleaning text | Unicode NFC, and a warning for old Vietnamese fonts (VNI, TCVN3) | The same Vietnamese letter can be encoded in several ways |
| Splitting | Our own splitter, which follows headings, chapters, and articles | Every passage knows which section it belongs to |
| PDF pages | Sentences are joined across pages; repeated headers and footers are removed | No sentence is cut in half |
| Embeddings | The workspace's own embedding model | Reuses the saved keys |
| Cost | Vectors cached by the SHA-256 of the text | Indexing again does not pay for unchanged text |
| Temporary failures | Up to 5 retries per batch, then a later task continues | A long document survives rate limits |
| Compressed files | What a DOCX or XLSX unpacks to is limited before it is read | A small file cannot fill the memory of the worker or the API |
| A worker that dies | The document is tried once more, then marked as failed | One file cannot stop the worker again and again |

### Searching and answering

| Need | What we use | Why |
|---|---|---|
| Vector search | `pgvector` with an HNSW index, one table per knowledge base | No second database |
| Keyword search | PostgreSQL `tsvector` filled by our own tokenizer | The built-in parser does not split Chinese or Japanese |
| Tokenizer | Words for Vietnamese and English, pairs of characters for Chinese and Japanese | Documents and questions are split the same way |
| Fetch more, then choose | 50 to 200 candidates per method, then the best `top_k` (4 by default) | A good passage is not dropped early |
| Combining results | Reciprocal Rank Fusion, k = 60, vector weight 0.7; a weighted sum is optional | Compares positions, so different score scales do not matter |
| Reranking | A Cohere-compatible API, off by default | If it fails, the normal order is used |
| Follow-up questions | A model rewrites the question from the last 4 turns, within 8 seconds | "Is he still alive?" needs to know who "he" is |
| Reading around a passage | The `read_document_context` tool | The answer may be in the next passage |
| Citations | The model writes `[src:id]`; the server turns it into `[1]` while streaming | Only sources that were cited are shown |
| Hidden instructions | Passages are wrapped in `<source>` tags and described as data | A document may contain false commands |
| Knowledge graph | LightRAG as a library, stored in PostgreSQL | No extra service to run |

## Where the code is

| Part | Folder in `api/` |
|---|---|
| Managing knowledge bases | `services/knowledge/` |
| Reading files | `adapters/readers/` |
| Splitting and tokens | `domain/ingestion/` |
| Indexing | `services/ingestion/`, `services/embeddings/`, `tasks/ingestion.py` |
| Searching | `services/retrieval/`, `domain/retrieval/`, `adapters/vector_store/` |
| Citations | `domain/prompts/citations.py` |
| Knowledge graph | `services/knowledge_graph/`, `adapters/knowledge_graph/` |
| External knowledge | `services/external_knowledge/` |

Admin UI: `web/src/features/knowledge/`. User guide: [knowledge bases](../../guide/08-knowledge-bases.md).

## Before you change it

### Must stay true

| Rule | Where it lives |
|---|---|
| Workspace, knowledge base, enabled state, and property conditions are filtered inside the search query, never afterwards | `_ACCESS` in `pgvector_index.py` |
| An Office file is checked with `check_unpacked_size` before any library opens it | `services/files/checks.py` |
| Documents and questions use the same normalization and tokenizer | `domain/ingestion/text.py`, `domain/ingestion/tokens.py` |
| The passages and index rows of a document are replaced in one transaction | `services/ingestion/indexing.py` |
| The score threshold is applied last, after combining and reranking | `services/retrieval/service.py` |
| Parent passages are looked up only after the best children are chosen | `retrieve_many` |
| A model can narrow the admin's conditions, never loosen them | `_narrowed` |
| Search settings belong to the caller, not to the knowledge base | `AppRetrievalSettings`, the workflow step, the retrieval test |
| A failing reranker, graph, external service, or query rewrite never fails the chat | `RetrievalWarning` |

### What changes together

| When you | Also change |
|---|---|
| Change how text is split | Raise `SPLITTER_VERSION`. Documents change only when they are indexed again |
| Change the tokenizer or normalization | Every document must be indexed again; until then, questions and documents do not match |
| Add a file type | A reader in `adapters/readers/`, the checks in `services/files/`, the upload form, and the guide |
| Add a search setting | The agent, the workflow Knowledge step, and the retrieval test |
| Add a way to read passages | Apply the same property conditions, as `read_document_context` does |
| Change what the model sees of a source | `domain/prompts/knowledge.py` and `domain/prompts/citations.py` together |
| Upgrade LightRAG | Check its tables; it writes to its own `knowledge_graph` schema |

### Tests to run

```bash
# in api/
uv run pytest tests/unit/domain/ingestion tests/unit/domain/retrieval tests/unit/domain/knowledge tests/unit/domain/prompts
uv run pytest tests/unit/services/ingestion tests/unit/services/retrieval tests/unit/services/knowledge tests/unit/services/embeddings
uv run pytest tests/integration/retrieval tests/integration/ingestion   # needs Docker

# in web/
pnpm vitest run src/features/knowledge
```

`tests/integration/retrieval/test_work_documents.py` checks real questions against sample contracts, policies, and manuals. Run it after any change to splitting or ranking.

### Already considered

| Idea | Decision |
|---|---|
| A separate vector database or Elasticsearch | Not used. PostgreSQL covers both kinds of search |
| Search settings on the knowledge base | Removed. One base serves agents with different needs |
| A splitting template per kind of document | Refused. One splitter follows the headings of all of them |
| Adding neighboring passages to every result | Refused. Parent-child splitting and `read_document_context` cover it |
| Several rewritten questions, or a made-up answer, per search | Refused. More cost, and wrong names in the results |
| Copying access rules into the vectors | Refused. The query joins the current rules |

## Sources

| Source | What we took |
|---|---|
| An established open-source LLM app platform (read in its source) | Parent-child splitting, the weighted score, the external knowledge contract, document properties |
| [RAGFlow](https://ragflow.io/docs/dev/) | Rewriting follow-up questions, search settings on the caller instead of the knowledge base, citation markers |
| [Onyx](https://github.com/onyx-dot-app/onyx) | Fetching more before reranking, reading neighboring passages |
| [LangBot](https://github.com/langbot-app/LangBot) | Splitting by section and keeping the heading path |
| [Anthropic: contextual retrieval](https://www.anthropic.com/engineering/contextual-retrieval) | Combining vectors, keywords, and reranking |
| Cormack et al., 2009 | Reciprocal Rank Fusion, k = 60 |
| [Spotlighting](https://arxiv.org/abs/2403.14720) | Marking documents as data |
| [pgvector](https://github.com/pgvector/pgvector) | HNSW, and iterative scans with filters |
| [PostgreSQL full-text search](https://www.postgresql.org/docs/17/textsearch-controls.html) | Ranking by how close words are |
| [Cohere rerank](https://docs.cohere.com/reference/rerank) | The rerank request format |
| [LightRAG](https://github.com/HKUDS/LightRAG) | The knowledge graph |
| [Docling](https://github.com/docling-project/docling-serve), [Unstructured](https://github.com/Unstructured-IO/unstructured-api) | Reading scanned documents |

**Our own choices:** one splitter for every field instead of a template per field, and numbering citations while the answer streams.
