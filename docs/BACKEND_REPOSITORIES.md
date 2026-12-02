# Rule catalog: repositories

## Scope

- Covers: reaching persistence through consumer-owned ports, reusing repositories, and the dependency direction between application services and persistence adapters.
- Does not cover: session lifecycle and query shape ([SQLAlchemy](BACKEND_SQLALCHEMY.md)), table and migration design ([database schema](BACKEND_DATABASE_SCHEMA.md)), or the overall slice pattern ([backend architecture](BACKEND_ARCHITECTURE.md)).

## Rules

### Reach persistence only through consumer-owned ports

- Category: maintainability
- Description: Application services never query tables or hold persistence models. Each service declares the persistence it needs as a port in its own module, and a repository implements that port. When a table already has a repository, extend it or let it implement the new port instead of adding a parallel query path.
- Domain boundary: domain code never calls repositories, including through abstract ports. Application services load the facts and save the results. Repositories may import domain types for mapping and may call pure domain behavior when a rule must be evaluated atomically with a write; they must not duplicate the policy.
- Suggested fix:
  - Look in `api/repositories/` for an existing repository first. If one exists, add the missing operation there.
  - Otherwise declare the port next to the service that needs it and implement it in `api/repositories/<area>/`. The repository owns its sessions, filters by the complete owner chain, and is wired only in the composition root. Query ports return plain records; no persistence models or sessions cross the port.
- Example:
  - Bad: a service opens a session, queries `documents`, edits the loaded model, and commits.
  - Good: the service calls `DocumentStore.disable(caller_scope, document_id)` on a port it declares; the repository performs the scoped write in one bounded transaction and reports a missing target with an application error.

### Enforce the permission filter inside retrieval repositories

- Category: security
- Description: Retrieval is where a permission leak happens. The vector-store and chunk repositories must apply the role filter derived from the verified caller inside the query itself (pre-filter), never after results are returned.
- Suggested fix: The retrieval port takes a required, non-optional permission scope built from the caller identity (`workspace_id`, knowledge base, allowed roles). There is no overload or default that searches without it. Document on the port that results never include chunks outside that scope.
- Example:
  - Bad: `search(query, top_k)` followed by `[c for c in results if allowed(c)]`. Filtering afterwards returns fewer than `top_k` results and leaks through scores, counts, and timing.
  - Good: `search(scope, query, top_k)` where `scope` becomes a metadata condition in the vector query.

### Keep shared reads in one port

- Category: maintainability
- Description: Filters, joins, and pagination for one business area repeated across several services drift apart, and one of them eventually forgets the owner filter.
- Suggested fix: Let those services share one query port for that area, implemented by one repository.
