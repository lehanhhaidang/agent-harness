# Rule catalog: SQLAlchemy

## Scope

- Covers: session and transaction lifecycle, query construction, owner scoping, raw SQL boundaries, and write-path concurrency safeguards.
- Does not cover: table, model, and migration design ([database schema](BACKEND_DATABASE_SCHEMA.md)).

Persistence is synchronous (see [backend architecture](BACKEND_ARCHITECTURE.md#execution-model)), so examples use `Session`.

## Rules

### Bound every transaction explicitly

- Category: correctness
- Description: A missing commit silently drops a write. A long transaction holds locks and invites deadlocks.
- Suggested fix:
  - Use `with Session(engine) as session, session.begin():` for a write unit, or call `session.commit()` explicitly.
  - Keep the transaction short. No model calls, tool calls, embedding, HTTP, or heavy computation inside it.
- Example:
  - Bad:
    ```python
    with Session(engine) as session, session.begin():
        doc = session.get(Document, doc_id)
        doc.status = DocumentStatus.INDEXING
        chunks = embedder.embed(texts)  # network I/O while holding the transaction
    ```
  - Good:
    ```python
    with Session(engine) as session, session.begin():
        mark_indexing(session, owner, doc_id)
    chunks = embedder.embed(texts)
    with Session(engine) as session, session.begin():
        save_chunks(session, owner, doc_id, chunks)
    ```

### Scope every query by its owner chain

- Category: security
- Description: Every read and write of owned data must filter by the full owner chain, or one user reads or changes another user's data.
- Owner chains in this project. Every chain starts with `workspace_id`; a self-hosted install has one default workspace, but queries still filter by it so multi-tenant hosting needs no query rewrite:
  - Admin-managed configuration (apps, prompts, knowledge bases, tools, provider credentials): `workspace_id`, plus `app_id` where the entity belongs to an app.
  - End-user data (conversations, messages, approval requests): `workspace_id`, `app_id`, `end_user_id`.
  - Knowledge (documents, chunks): `workspace_id`, `knowledge_base_id`, plus the role permission filter at retrieval time.
- Suggested fix: Put every owner identifier in the `WHERE` clause and make the repository method require them as arguments. The `workspace_id` always comes from the admitted caller identity.
- Example:
  - Bad:
    ```python
    stmt = select(Conversation).where(Conversation.id == conversation_id)
    ```
  - Good:
    ```python
    stmt = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.workspace_id == workspace_id,
        Conversation.app_id == app_id,
        Conversation.end_user_id == end_user_id,
    )
    ```

### Prefer SQLAlchemy expressions over raw SQL

- Category: maintainability
- Description: Expressions are composable, typed, portable across supported databases, and safe from injection. Raw SQL is for constructs SQLAlchemy cannot express cleanly, and dialect-specific SQL (pgvector or `pg_bigm` operators) belongs only inside the plugin that targets that dialect.
- Suggested fix: Use `select`, `update`, `delete`. When raw SQL is required, keep it inside the repository, use bound parameters only, and comment why.

### Protect contested writes

- Category: correctness
- Description: Writers that race can silently overwrite each other. Choose the safeguard by contention and scope.
- Suggested fix:
  - **Conditional write / optimistic lock** for low contention: guard the `WHERE` with the expected state or version and treat `rowcount == 0` as a conflict.
  - **`SELECT … FOR UPDATE`** for high contention on the same rows. Keep the transaction short.
  - **Redis lock** when the critical section spans processes or non-database steps.
  - **Unique constraint** for "at most once" rules, translated into the slice's error.
- Example (approval decision):
  ```python
  result = session.execute(
      update(ApprovalRequest)
      .where(
          ApprovalRequest.id == request_id,
          ApprovalRequest.workspace_id == workspace_id,
          ApprovalRequest.app_id == app_id,
          ApprovalRequest.status == ApprovalStatus.WAITING,
      )
      .values(status=decision, decided_by=approver_id, decided_at=now)
  )
  if result.rowcount == 0:
      raise ApprovalAlreadyDecidedError(request_id)
  ```

### Close the session before returning

- Category: correctness
- Description: Lazy relationships and detached instances that escape the session fail later and far from the cause.
- Suggested fix: Map rows to plain records inside the session. Load related data explicitly (join or batch query), not through lazy attributes after return.
