# P4-10: Workflow engine

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Run workflows drawn on the canvas: a graph of typed nodes started by a trigger, executed in the background, resumable after approvals and worker restarts. ([P4 step 10](../phases/P4.md#10-workflow-engine)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; the reference platform's workflow code for patterns (read, not copied).

- Data: workflows (per workspace, optionally per app), a draft graph (JSON nodes and edges), published versions, and runs with per-node records (inputs, outputs, status, timing, error).
- Variables: each node's outputs are addressable by later nodes (`{{node_id.field}}`); the start node exposes trigger inputs.
- Execution: one task per run on a background queue; nodes run in topological order, branches by if/else and classifier, iteration over lists with a concurrency limit, loops with a maximum count.
- Agent nodes run an app as a chosen role through the P3 runtime; tool nodes call registry tools with P3 policy and approval; human input nodes pause the run (P4 input requests) and resume it.
- A node failure fails the run unless the node is set to continue on error; a run can be retried from the failed node.

## 3. Access and limits

- Owners and admins build and publish; runs act through the roles chosen for their agent and tool nodes. Limits follow the phase plan, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- Which engine to reuse, or whether to write a small interpreter (pydantic-graph builds graphs from code, not user JSON).
- Run limits: nodes per workflow, iterations, run time (propose defaults in the spec).
