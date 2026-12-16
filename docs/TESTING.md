# Testing

## Layers

| Layer | Test type | Dependencies | Location |
|---|---|---|---|
| Domain | Unit | none | `api/tests/unit/domain/...` |
| Application services | Unit | in-memory fakes of their ports | `api/tests/unit/services/...` |
| Repositories | Integration | real PostgreSQL | `api/tests/integration/repositories/...` |
| Adapters (Redis streams, crypto, rate limit) | Integration | real Redis | `api/tests/integration/adapters/...` |
| Provider plugins | Unit | recorded or fake HTTP responses; never real keys in CI | `api/tests/unit/providers/...` |
| Controllers | Integration | FastAPI test client over the real composition root, with real PostgreSQL and Redis | `api/tests/integration/controllers/...` |
| Celery tasks | Integration | tasks called directly (eager), real PostgreSQL and Redis | `api/tests/integration/tasks/...` |
| Migrations | Integration | real PostgreSQL: upgrade to head, downgrade to base | `api/tests/integration/migrations/...` |

The unit tree mirrors the source tree: `api/services/accounts/setup.py` is tested in `api/tests/unit/services/accounts/test_setup.py`.

## Rules

- Test behavior through the module's interface, not its internals.
- Fakes over mocks. A fake of a port is a small, honest in-memory implementation kept next to the tests (`api/tests/fakes/`). Use `unittest.mock` only for things that have no port, such as time, and prefer passing time in.
- Do not claim coverage you do not have: a test with a fake does not prove the real adapter works. Every adapter has its own integration test.
- Integration tests use testcontainers: one PostgreSQL and one Redis container per test session, tables truncated (`TRUNCATE … RESTART IDENTITY CASCADE`) and Redis flushed between tests. They need Docker.
- No test reaches the internet. Live provider checks are manual (the Admin UI "test connection").
- Every bug fix starts with a test that reproduces it.
- Security invariants get explicit tests: owner scoping, retrieval scope filters, JWT validation failures, CSRF rejection, origin allowlist.

## Commands

- Unit tests: `uv run --project api pytest api/tests/unit`
- Integration tests: `uv run --project api pytest api/tests/integration`
- One file: `uv run --project api pytest api/tests/unit/<path>`

CI runs unit tests on every push and integration tests on every push that touches `api/`.

## Frontend

See [frontend architecture](FRONTEND_ARCHITECTURE.md). Vitest covers hooks and components; end-to-end checks of the widget run in a browser against the dev host page.
