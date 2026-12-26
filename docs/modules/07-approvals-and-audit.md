# 7. Approvals and audit log

## What it does

Some actions need a person: sending an email, refunding money, changing data. The run pauses, asks, and continues after the answer.

**One approval:** the agent asks for a tool → the run is saved and its worker is freed → an admin or the user decides → the same run continues.

| Feature | Details |
|---|---|
| When to ask | Always, never, or only when arguments match a rule, such as `amount > 100` |
| Who decides | An admin in the Approvals inbox, or the user in the chat |
| Time to decide | 24 hours for an admin, 30 minutes for a user (suggested) |
| Nobody decides | Rejected, unless the admin chose otherwise |
| Questions | An agent can ask yes or no, a choice, or a short form |
| Secret fields | A key goes straight to its handler; the model never sees it |
| Audit log | Tool calls, decisions, and configuration changes; filters and CSV export |

**Not supported yet:** editing the arguments before approving, and approving by email.

## Technology and techniques

| Need | What we use | Why |
|---|---|---|
| Pausing | Pydantic AI deferred tools, with the conversation saved in PostgreSQL | A pause can last days without holding a worker |
| Continuing once | A lock and a conditional update | Two clicks do not continue the run twice |
| Never acting twice | The call is recorded before the tool runs | If a worker dies during a call, the result is unknown, so the call is not repeated |
| Unclear conditions | A missing value or wrong type asks for approval | When in doubt, a person decides |
| Conditions | Stored as data, never run as code | An admin's rule cannot execute anything |
| Changed settings | The policy is checked again when the run continues | A tool blocked in the meantime does not run |
| Timeouts | A periodic job, not a delayed task | Celery on Redis redelivers tasks with long delays |
| Forms | A small subset of JSON Schema, plus a `secret` format | The same form works in the widget, the API, and channels |

## Where the code is

`api/services/{approvals,tool_calls,audit}/`, `api/domain/tools/policy.py`, `api/domain/inputs/`, `api/tasks/approvals.py`, `web/src/features/{approvals,audit}/`. User guide: [approvals and audit log](../../guide/12-approvals-and-audit-log.md).

## Before you change it

### Must stay true

| Rule | Where it lives |
|---|---|
| A tool acts at most once per call, whatever happens to the worker | `services/tool_calls/ledger.py` |
| A call is stored before the tool runs, never after | `ToolLedger.invoke` |
| Only the approver named by the policy may decide | `services/approvals/contracts.py` |
| An approved call is refused when the agent no longer has the tool | `_still_allowed` in `services/chat/service.py` |
| A condition that cannot be judged asks for approval | `domain/tools/policy.py` |
| A secret answer reaches only its handler; it is never stored, logged, or shown to the model | `domain/inputs/forms.py` |
| The audit log is only added to, in the same transaction as what it describes | `services/audit/`, `ExecutionStore` |
| A form written by a model can never ask for a secret | `providers/tool/ask.py` |

### What changes together

| When you | Also change |
|---|---|
| Add a kind of question | `domain/inputs/forms.py`, the chat widget, `/v1`, and the buttons of channels |
| Add something that waits | A time limit, and the periodic job that ends it; never a delayed task |
| Add an audit action | `AuditAction` and its texts; a web test fails while one is missing |
| Add a chat surface | How it shows a waiting call, or refuse such calls there with a clear reason |
| Store more in the audit log | Check that no setting value or secret goes in |

### Tests to run

```bash
# in api/
uv run pytest tests/unit/services/tool_calls tests/unit/domain/test_tool_policy.py tests/unit/domain/test_input_forms.py
uv run pytest tests/integration/controllers/test_approvals.py tests/integration/controllers/test_input_requests.py   # needs Docker

# in web/
pnpm vitest run src/features/audit src/features/chat-widget src/shared/i18n
```

### Already considered

| Idea | Decision |
|---|---|
| Repeating a call whose result is unknown | Refused. It could send or pay twice |
| Editing arguments before approving | Put off |
| Conditions written as code | Refused. They are data, so nothing can be executed |
| Rejecting by default when time runs out | Kept as the suggested default; an admin may choose otherwise |

## Sources

| Source | What we took |
|---|---|
| [Pydantic AI: deferred tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/) | Pausing and continuing an agent |
| [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/human_in_the_loop/) | Asking for approval when arguments cannot be read |
| [LangChain: human in the loop](https://docs.langchain.com/oss/python/langchain/human-in-the-loop) | Matching each decision to a call by its id |
| [MCP elicitation](https://modelcontextprotocol.io/specification/latest/client/elicitation) | The form format, and keeping secrets away from the model |
| [Celery with Redis](https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html) | Why long waits need a periodic job |
| An established open-source LLM app platform (read in its source) | Continuing on the same message |

**Our own choices:** acting at most once when a result is unknown, and secret fields with their own handler.
