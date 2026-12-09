# P4-11: Workflow canvas

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Give admins a drag-and-drop canvas to build, test, and publish workflows. ([P4 step 11](../phases/P4.md#11-workflow-canvas)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; the reference platform's workflow code for patterns (read, not copied).

- React Flow canvas: a node palette, connecting edges, a side panel per node with its settings and variable pickers.
- Validation before publish: unconnected nodes, missing settings, unknown variables, cycles outside loops.
- Test run from the canvas with per-node results shown on the nodes; run history with the same view.
- Draft, publish, and version history with restore, like prompts; labels in English and Vietnamese.

## 3. Access and limits

- Owners and admins build and publish; runs act through the roles chosen for their agent and tool nodes. Limits follow the phase plan, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- Check `@xyflow/react` (current name of reactflow): license, React 19 support, and bundle size.
