# P7-06: Langfuse tracing

**Status:** draft, waiting for the owner's approval.

## 1. Goal

Send one trace per chat run to Langfuse, configured per app, through a tracing port with Langfuse as its first plugin ([P7 step 6](../phases/P7.md#6-langfuse-tracing)). Admins can then inspect each answer's prompt, retrieval, model call, cost, and timing in Langfuse. A tracing failure never affects a chat.

## 2. Behavior

Sources:
- **The reference platform's Langfuse plugin** (read in its code, `providers/trace/trace-langfuse`):
  - It has no Langfuse SDK. It encodes spans as OTLP and posts them to `{host}/api/public/otel/v1/traces` with `Authorization: Basic base64(public_key:secret_key)`, through its egress client.
  - It verifies the keys with `GET {host}/api/public/projects`.
  - Tracing is configured per app.
- **P7 decisions:**
  - Sending happens from the worker after the run ends, through the SSRF-safe client.
  - User identity is sent only as the end-user id.
  - A trace holds the model call, retrieval, the deployment kind, and timings.
- **Langfuse documentation** describes the OpenTelemetry endpoint and the `langfuse.*` span attributes. Check the exact attribute names before coding.

### Normal path

1. **Configure**
   - *Input:* `PUT /console/api/apps/{app_id}/tracing` with `{provider: "langfuse", enabled: true, public_key, secret_key, host}`. The host is optional and defaults to Langfuse Cloud.
   - *Result:*
     - The keys are checked with one `GET {host}/api/public/projects`. They are saved encrypted, and `200` returns the settings with the secret masked.
     - `GET` reads the settings. `DELETE` removes them.
     - A masked secret left unchanged keeps the stored one, as with provider keys.

2. **One trace per chat run**
   - *Result:* After a chat run ends (succeeded, stopped, or failed) on an app with tracing enabled, the worker queues `tracing.export(run_id)` on the `default` queue. The task reads the stored run and message, builds the trace, and posts it.
   - Trace contents:
     - **Root span `chat`:**
       - attributes: app, deployment kind, deployment name, role name, prompt version, conversation id, end-user id (the Agent Harness id, never a name or email), status, and error code;
       - input: the question; output: the answer.
     - **Span `retrieval`:** the query, and per source the document name, page, score, and knowledge base.
     - **Generation span `model`:** provider, model, the rendered system prompt and the question, the answer, token usage (input, output, cached), and the latency.
   - Timestamps come from the stored run, so a trace sent late still shows the real times.

3. **Evaluation runs**
   - App rows of evaluation runs (step 3) are traced the same way when the app has tracing on. They are marked `deployment kind = evaluation` and tagged with the evaluation run id.

### Edge cases and errors

4. **Bad keys or an unreachable host on save:** `422 tracing_check_failed` with `auth` or `unavailable`. A host on a blocked address returns `blocked_address`. Nothing is saved.
5. **Langfuse down when sending:** the task retries 3 times with backoff and then logs and drops the trace. The chat is never affected, and nothing is shown to end users.
6. **Tracing turned off or removed** after a run but before export: the task finds no enabled settings and does nothing.
7. **Large content:** prompt, answer, and source texts are cut to 32,000 characters each, with a marker.

## 3. Access and limits

- Owners and admins configure tracing.
- What is sent: questions, answers, prompts, retrieved excerpts, and the end-user id. The settings page says so plainly, because these may hold personal data.
- Operator setting: `TRACING_EXPORT_TIMEOUT_SECONDS` (default 10).

## 4. Not in this step

- Other tracing plugins (Phoenix, Opik, a generic OTLP collector).
- Sampling.
- Tracing ingestion jobs.

## 5. Open questions

- None.
