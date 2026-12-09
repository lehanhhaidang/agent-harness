# P3-05: Code execution sandbox

**Status:** approved by the owner (2026-12-09).

## 1. Goal

Let the model write and run Python as the `run_code` tool, isolated from the harness, with limits ([P3 step 5](../phases/P3.md#5-code-execution-sandbox)). The sandbox is a port with providers, like models, so the admin chooses how code runs: a light built-in interpreter, or a full Python sandbox for data work.

## 2. Behavior

Sources (read 2026-12-09):
- **Pydantic's `mcp-run-python`** (Pyodide on Deno), the phase plan's first candidate, was [archived on 2026-01-30](https://pypi.org/project/mcp-run-python/). Its maintainers said there is "no safe way to run Python within pyodide safely with reasonable latency". Sandbox escapes were reported against it ([CVE-2026-25904](https://www.miggo.io/vulnerability-database/cve/CVE-2026-25904)). **It is ruled out.**
- **Pydantic Monty** ([README](https://raw.githubusercontent.com/pydantic/monty/main/README.md), [docs](https://pydantic.dev/docs/monty/)):
  - an MIT-licensed Python interpreter written in Rust; version 1.0 is declared ready for production;
  - it runs a subset of Python with a short list of standard library modules and no third-party packages;
  - "Filesystem, environment variables and network do not exist inside the sandbox". Code reaches the host only through functions we pass in;
  - memory and time limits are enforced by the interpreter;
  - Pydantic AI runs it in a pool of worker processes, with defaults of 30 s and 256 MiB per call;
  - OS-level isolation is a commercial extra;
  - `pydantic-monty` 1.7.0 on PyPI requires Python 3.11 or later, so it fits our 3.13.
- **Pydantic's [code mode vs sandboxes](https://pydantic.dev/articles/code-mode-vs-sandboxes.md)** (2026-11-10): "Code mode is not a sandbox". Code that needs full CPython and packages such as pandas needs a real sandbox: a cloud sandbox or a microVM.
- **Pydantic AI Harness sandboxes** ([E2B](https://pydantic.dev/docs/ai/harness/e2b-sandbox/), [Docker](https://pydantic.dev/docs/ai/harness/docker-sandbox/), [Bubblewrap](https://pydantic.dev/docs/ai/harness/bubblewrap-sandbox/), [Modal](https://pydantic.dev/docs/ai/harness/modal-sandbox/)):
  - shell and file tools for coding agents, which is broader than `run_code`;
  - `DockerSandbox` drives the host's `docker` CLI, which would need the Docker socket inside our container, and that is root on the host;
  - E2B runs each sandbox in a Firecracker microVM.
- **Comparisons of agent sandboxes** ([Better Stack](https://betterstack.com/community/comparisons/best-sandbox-runners/), [Northflank](https://northflank.com/blog/self-hosted-ai-sandboxes), [Beam](https://www.beam.cloud/blog/how-to-self-host-code-sandbox)):
  - plain Docker shares the host kernel and is weak for model-written code; gVisor or microVMs are the usual advice;
  - self-hosting E2B means a Terraform, Nomad, and Consul deployment;
  - the reference platform's own sandbox (Apache-2.0, Go, seccomp and chroot, Python and Node.js) is a lighter container service.
- **The reference platform** runs code in that separate sandbox service, which it reaches over the internal network with an API key (`CODE_EXECUTION_ENDPOINT`).
- **n8n** ([task runners](https://docs.n8n.io/hosting/configuration/task-runners), [hardening](https://docs.n8n.io/deploy/host-n8n/configure-n8n/security/harden-task-runners/)): code runs in task runners; external mode, a sidecar container from a separate image, is recommended for production, and in queue mode each worker needs its own runners sidecar.
- **Celery** ([issue 1709](https://www.github.com/celery/celery/issues/1709)): since 3.1 the prefork pool runs tasks in daemon processes, and Python does not let a daemon process start children, so a process pool cannot be created inside a task. Our worker uses the prefork pool.

### The port

1. **`CodeSandbox` port and providers**
   - *Result:*
     - A new plugin kind, `code_sandbox`, with a manifest and credential form like the others.
     - Its one operation is `run(code, limits) → RunResult {stdout, stderr, result, error_code, duration_ms}`.
     - The `run_code` tool, in a new native `code` plugin added by this step, calls whichever provider the workspace chose.
     - `docs/BACKEND_PLUGINS.md` gains the `code_sandbox` kind in its table of plugin kinds.
     - Providers in this step (owner, 2026-12-09):
       - **Monty** (built-in, the default): runs in a small `sandbox` service of our own in compose, reached by the worker over the internal network with a key, as the reference platform and n8n run code apart from their workers.
       - **E2B**: full CPython with packages in a microVM, using E2B's cloud with the admin's key, or a self-hosted E2B URL.
     - A self-hosted container sandbox is left for later.

2. **Choose a provider**
   - *Input:* `PUT /console/api/code-sandbox` with the provider and its credentials. E2B needs an API key and, optionally, a base URL for self-hosted E2B; the URL goes through the guarded client.
   - *Result:*
     - Credentials are stored encrypted and masked on read, like providers.
     - `POST /console/api/code-sandbox/check` runs `print(1+1)` and reports `ok` or an error kind.

### `run_code`

3. **A run**
   - *Input:* The model calls `run_code {code: "sum(x*x for x in range(10))"}`.
   - *Result:* The tool returns stdout, then stderr if any, then the value of the last expression (`285`), cut to the result size limit. Each part is labelled.

4. **Limits**
   - *Result:* Admin settings, with suggested defaults under operator ceilings:
     - 10 s wall time;
     - 256 MB memory;
     - 20,000 characters of output.
   - Running past a limit fails with `sandbox_timeout`, `sandbox_memory`, or `sandbox_output_limit`, and the model may try again within the run's tool call limit.

5. **No network, no host access**
   - *Result:*
     - With Monty, the network, the file system, and environment variables do not exist inside the sandbox, so code cannot reach the harness or its secrets.
     - With E2B, the sandbox is a separate microVM. Its internet access is off by default, with an admin setting to turn it on per workspace (owner, 2026-12-09).
     - Code that imports a module the provider does not offer gets the provider's error as `stderr` and status `failed` with `sandbox_error`. Monty does not offer `os`, `socket`, `subprocess`, or third-party packages.

6. **Each call starts clean**
   - *Result:* Every `run_code` call runs in a fresh interpreter or sandbox. Variables do not survive between calls, so the model sends the whole program each time. This matches Pydantic AI's `run_code`. Keeping one E2B sandbox per run, so that variables persist like a notebook, is left for later (owner, 2026-12-09).

7. **Provider unavailable**
   - *Result:* E2B unreachable or the key refused → `sandbox_unavailable` with the error kind. The run continues, as for any failed tool.

## 3. Access and limits

- Only owners and admins choose the provider and its limits. End users reach `run_code` only through an app's policy (step 6).
- Monty runs in the `sandbox` service, never in the API or the chat worker, so a crash or runaway allocation cannot take the worker down, and the worker's prefork pool never has to start child processes. The service has no access to the database, Redis, or the master key, and its own process count is an operator setting with a suggested default of 2.

## 4. Not in this step

- Files in and out of the sandbox (uploading a spreadsheet, returning a chart image).
- Notebook-style sessions that keep variables between calls.
- "Code mode", where the model's program calls other tools as Python functions (Pydantic AI `CodeMode`).
- Node.js or other languages.
- A self-hosted container sandbox. If one is added later, the reference platform's sandbox image (Apache-2.0, seccomp) is the lightest proven option. Its image name must stay out of this repository, so we would build and publish our own copy, keeping its license notice. gVisor and self-hosted E2B are the heavier options.

## 5. Open questions

- None (settled with the owner, 2026-12-09):
  - Monty as the built-in default and E2B for full Python;
  - E2B internet off by default, with an admin switch;
  - a fresh state for every call.
- Check when coding:
  - which `pydantic-monty` API sets the time and memory limits;
  - whether E2B's Python SDK accepts our guarded HTTP client for a self-hosted URL. If it does not, only E2B's own cloud endpoint is allowed, as the plugin rules require.
