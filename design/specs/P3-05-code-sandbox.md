# P3-05: Code execution sandbox

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Let the model write and run Python in an isolated sandbox, with limits, as the `run_code` tool. ([P3 step 5](../phases/P3.md#5-code-execution-sandbox)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis.

- `run_code(code)` returns stdout, stderr, and the value of the last expression, cut to the result size limit.
- Limits (admin-set, suggested): 10 s wall time, 256 MB memory, 20,000 characters of output, no network, no access to the host file system.
- Code that times out, runs out of memory, or tries the network fails with `sandbox_timeout`, `sandbox_memory`, or `sandbox_blocked`.
- The sandbox runs as its own service; the harness reaches it over the internal network only.

## 3. Access and limits

- Owners and admins create and configure tools; which roles may call them is set per app (step 6).

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- Which sandbox to reuse: Pydantic's `mcp-run-python` (Pyodide on Deno, as an MCP server) or a sandbox container like the reference platform's; compare isolation, available packages, start-up time, and license.
