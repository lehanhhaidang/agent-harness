# 10. Workflows

## What it does

A **workflow** is a graph of steps drawn on a canvas. It holds the fixed part of a process. An agent handles the parts that need judgment, and the two can call each other.

**Life of a workflow:** draft → test → publish a version → turn on → every run keeps the input and output of each step.

| Ways to start | Steps |
|---|---|
| By hand or as a test | **AI:** agent, model, knowledge |
| Schedule | **Flow:** condition, switch, for each, loop, wait, sub-workflow, stop with an error |
| Webhook, with or without a reply | **Data:** filter, sort, merge, summarize, remove duplicates, Python code, and more |
| Public form | **Files and data:** HTTP request, data tables, spreadsheets, archives, RSS |
| Message to a bot, widget, or API | **People:** ask an admin, ask the person chatting, send a message |
| Agent, API key, or MCP client | **Services:** see [Service integrations](11-service-integrations.md) |
| Stream of events (SSE) | |
| Failure of another workflow | |

**On the canvas:** undo and redo, copy and paste, automatic layout, notes, test data pinned to a step, running one step with earlier results, and a list of unpublished changes.

**Not supported yet:** running branches or items at the same time, and a standalone chat page for a workflow.

## Technology and techniques

| Need | What we use | Why |
|---|---|---|
| Canvas | React Flow (`@xyflow/react`), `elkjs` for layout | Mature libraries for graph editors |
| Undo and redo | `zustand` with `zundo` | One history for every kind of change |
| Variables | `{{step.field}}` in a Lexical editor | A variable moves and deletes as one piece |
| Running | Our own engine in Celery; every step's result is stored | Another worker continues when one dies |
| Choosing the next step | Each connection is unknown, taken, or skipped | Branches that meet again run the next step once |
| Fixed runs | A run keeps the graph it started with | Publishing does not change a run in progress |
| Waiting | A waiting run holds no worker | People may answer days later |
| Not sending twice | Every step is marked as none, read, or write; a write with an unknown result is not repeated | A crash cannot send a message twice |
| Items seen before | Claimed during a run, released when nothing was sent | A failed run does not lose new items |
| Schedules | `croniter`, with time zones | Standard cron expressions |
| Results with a fixed shape | A closed subset of JSON Schema, always checked | A model's answer is never trusted as it is |
| Large data | At most 16 MB per step | Limited by size, not by number of rows |
| Webhook replies | Fixed content types, no HTML | A workflow cannot run a script on the Admin UI's address |
| Offered to other programs | A Streamable HTTP MCP server and `/v1/workflows` | An API key reaches only the workflows an admin listed |
| Sharing | Export and import as JSON | Connections and credentials are left out and chosen again |

## Where the code is

| Part | Folder |
|---|---|
| Graph, checks, and data rules | `api/domain/workflows/` |
| Engine and steps | `api/services/workflows/` |
| HTTP, schedules, and event streams | `api/adapters/workflows/` |
| Agents and API keys calling workflows | `api/services/tools/workflow_tools.py`, `api/services/tools/workflow_api.py` |
| Editor | `web/src/features/workflows/` |

## Before you change it

### Must stay true

| Rule | Where it lives |
|---|---|
| One worker moves a run at a time | `RunLock` in `WorkflowRunService.advance` |
| A run uses the graph it started with, never the current draft | `workflow_runs.graph` |
| A write whose result is unknown fails instead of running again. The exceptions find their own earlier work by a fixed id or claim | `_unknown_outcome` and `OWN_RECOVERY` in `services/workflows/runs.py` |
| A run and its open steps close in one transaction | `finish` and `_close_steps` in `run_repository.py` |
| Whatever ends a run also calls `_after_end`, which wakes the parent run or chat and stops children | `services/workflows/runs.py` |
| `_after_end` is safe to repeat, because a dead worker may leave it undone | The same file |
| A waiting step frees its worker instead of sleeping in it | `NodeWaitingError` |
| The API and the editor find the same problems in a graph | `api/tests/fixtures/workflow_checks.json`, tested on both sides |
| Who is chatting comes from the stored run, never from a model's arguments | `start.caller` |

### What changes together

**A new step type**

1. API: `NodeType` in `enums/workflows.py`, a `Definition` in `domain/workflows/`, and a runner registered in `services/workflows/`.
2. `effect` in the `Definition`: `none`, `read`, or `write`. The default is `none`, so forgetting it on a step that sends something allows sending twice.
3. Editor, in `web/src/features/workflows/`: `CHECKS` in `checks.ts`, `STARTER_SETTINGS` in `graph.ts`, `ICONS` in `node-card.tsx`, `FORMS` in `node-settings.tsx`. The type check fails while one is missing.
4. Shared cases in `workflow_checks.json`, and texts in both `en` and `vi`.
5. The generated client: export the OpenAPI schema, then run `pnpm api:generate`.

**Other changes**

| When you | Also change |
|---|---|
| Add a service, or an operation to one | `service_catalog.py`, `integrations/`, and the `services` part of `workflow_checks.json`; the form is drawn from the catalog |
| Add a setting that holds an id of the workspace | `_SLOTS` in `services/workflows/packages.py`, or the id leaves with an exported file |
| Add a field to a node, connection, or note | `parse` and `dump` in `domain/workflows/graph.py`, and `graph.ts`; unknown fields may be lost when saving |
| Change what an existing step does | Add a new `version` of it, so saved workflows keep working |
| Add a write that can fail before it acts | `NOT_STARTED` in `services/workflows/claims.py`, so new items come back after the failure |
| Add a way to start a run | `RunTrigger`, and a run id derived from the request, so a repeated request starts nothing twice |

### Tests to run

```bash
# in api/
uv run pytest tests/unit/domain/workflows tests/unit/services/workflows
uv run pytest tests/integration/controllers/test_workflow_runs.py   # needs Docker; choose the files near your change

# in web/
pnpm vitest run src/features/workflows
pnpm typecheck
```

| Change | Look at first |
|---|---|
| Crashes and repeated actions | `test_recovery.py`, `test_requeue.py`, `test_retries.py` |
| Stopping and ending | `test_stopping.py`, `test_child_runs.py` |
| Items seen before | `test_claims.py`, `test_marks.py` |
| Loops with several steps | `test_containers.py` |
| Testing one step | `test_partial_runs.py` |
| A new route | `test_workspace_isolation.py` |

### Already considered

| Idea | Decision |
|---|---|
| Copying code from n8n | Never. Its license does not allow it; only behavior is followed |
| `pydantic-graph` as the engine | Not used. It builds graphs from Python code, not from what a user draws |
| A record of every single outgoing action | Put off. Unknown results are handled per step |
| Running branches or items in parallel | Put off. One step at a time keeps recovery simple |
| Loops inside loops | Not in the first version |
| Letting a webhook answer with HTML | Refused. The address is shared with the Admin UI |
| Importing n8n files | Not planned |

## Sources

| Source | What we took |
|---|---|
| [n8n](https://docs.n8n.io/) (behavior only, no code) | Data steps, partial runs, pinned data, webhook replies, chat triggers, keyboard shortcuts |
| An established open-source LLM app platform (read in its source) | The three states of a connection, containers for loops, editor layout |
| [React Flow](https://github.com/xyflow/xyflow), [elkjs](https://github.com/kieler/elkjs) | The canvas and its layout |
| [Model Context Protocol](https://modelcontextprotocol.io) | Offering workflows as tools |
| AWS Step Functions, Temporal, Airflow | What happens to open steps when a run is stopped |

**Our own choices:** marking what each step does to the outside world, and releasing claimed items when nothing was sent.
