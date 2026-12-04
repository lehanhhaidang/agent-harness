# 3. RAG

**Status:** decided.

## Decisions

- **Knowledge bases** have a chunk mode and an index method, chosen at creation:
  - Chunk modes: **General** (one level) and **Parent-child** (search small child chunks, return the larger parent for context; parent can be a paragraph or the full document).
  - Index method: high quality (embeddings; vector, full-text, or hybrid search). A keyword-only economical index may come later.
- **Retrieval settings:** vector, full-text, or hybrid; hybrid either by **weights** (semantic vs keyword) or by a **rerank model**; `top_k` and a score threshold. When rerank is on, `top_k` and the threshold apply after reranking. Rerank is a switch in the retrieval settings; rerank models are provider plugins (local bge-reranker, Cohere, Jina).
- **Full-text search** uses the vector store's own full-text capability. For pgvector, the default is PostgreSQL full-text search, with optional `pg_bigm` (bigram matching, language-independent) for languages that need it.
- **Ingestion pipeline** with replaceable steps (data source, parser, chunker, embedder) as plugins. First version: one parser (Docling).
- **Content hashing:** SHA-256 per chunk for incremental ingestion and duplicate checks; document embeddings are cached by (provider, model, hash); query embeddings are cached in Redis with a TTL.
- **Each ingestion operation is a Celery task** (index, update, sync, enable or disable segments). Synced sources re-index a changed document as a whole.
- **External Knowledge API:** connect an external RAG service through one contract: `POST {url}/retrieval` with a bearer key and a body of `knowledge_id`, `query`, `retrieval_setting {top_k, score_threshold}`, and optional `metadata_condition`; it returns `records[] {content, score, title, metadata}`. The harness also sends the verified caller identity as `user {id, anonymous, roles[, attributes]}` so the external service can filter (component 5); how much is sent is chosen per connection (`none`, `id_and_roles` by default, or `full`).
- **Metadata filtering** is the hook for permissions (component 5).
- **Multilingual:** multilingual embedding models by default (for example bge-m3).

## Research notes

- Two-level chunking resolves the tension between precise matching (small chunks) and enough context for the model (large chunks), at the cost of more vectors and more tokens per answer.
- PostgreSQL full-text search without a language configuration does not segment languages such as Vietnamese, Chinese, or Japanese well; `pg_bigm` with a GIN index matches on character bigrams and works without a language-specific tokenizer.
- Docling parses PDF and DOCX with OCR, is MIT-licensed, and runs fully local.

## Sources

- https://www.ibm.com/think/news/doclings-rise-llm-ready-data
- https://github.com/pgbigm/pg_bigm
