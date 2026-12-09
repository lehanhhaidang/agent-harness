# P3-04: Custom tools: OpenAPI import, HTTP tools, and apps as tools

**Status:** approved by the owner (2026-12-09).

## 1. Goal

Let admins create tools without writing code, in three ways ([P3 step 4](../phases/P3.md#4-custom-tools-openapi-import-http-tools-and-apps-as-tools)):
- by importing an OpenAPI or Swagger document;
- by defining an HTTP tool in a form;
- by offering another app of the workspace as a tool.

All three join the Tool Registry from P3-02, with `source` set to `openapi`, `http`, or `app`. Attaching them to apps and per-role policy come in step 6.

## 2. Behavior

Sources:
- **The reference platform** (read in its source):
  - **Parser** (`ApiBasedToolSchemaParser`):
    - accepts OpenAPI 3 in JSON or YAML (`yaml.safe_load`), converts Swagger 2.0 to OpenAPI 3.0, and also accepts an older plugin manifest format;
    - uses the first entry of `servers`;
    - resolves local `$ref`s by hand, one level deep;
    - when `operationId` is missing, makes one from the path and method;
    - takes the description from `description`, else `summary`, and warns when both are missing.
  - **Credentials of an imported API:** `auth_type` is `none`, `api_key_header` (header name and a prefix: `basic`, `bearer`, or `custom`), or `api_key_query` (parameter name). They are stored encrypted per import.
  - **App as a tool** (its workflow-as-tool): stored with name, label, description, the app id, a version, and a parameter configuration. Its inputs become the tool's parameters, and its usage is reported back to the caller.
- **OpenAI GPT Actions** ([production notes](https://developers.openai.com/api/docs/actions/production), [authentication](https://developers.openai.com/api/docs/actions/authentication)):
  - An action is an OpenAPI document, with each operation identified by its `operationId`.
  - Auth is none, an API key (Basic, Bearer, or a custom header), or OAuth. Each operation can opt out of auth through its `security`.
  - Without `x-openai-isConsequential`, GET operations run without confirmation and every other method asks first.
- **n8n's HTTP Request Tool** ([docs](https://docs.n8n.io/build/integrate-ai/ai-examples/use-ai-for-parameters)):
  - The admin marks which fields the model fills (`$fromAI`); an older version used `{placeholder}`s.
  - Its forum reports models struggling with free-form JSON bodies and arrays, and users recommend declaring explicit inputs instead.
- **OpenAI Agents SDK** (`Agent.as_tool()`): another agent called as a tool takes one input and returns its final output, with no memory of earlier calls.
- **Libraries:** [openapi-spec-validator](https://github.com/python-openapi/openapi-spec-validator) validates OpenAPI 2.0 (Swagger), 3.0, and 3.1, and comes from the same project as `jsonschema-path`, which resolves `$ref`s. Check the current function names when coding.

### OpenAPI import

1. **Import a document**
   - *Input:* `POST /console/api/tool-imports/preview` with:
     - the document as text (JSON or YAML) or an uploaded file; or a URL to fetch it from, fetched through the guarded client (owner, 2026-12-09);
     - a `name`.
   - *Result:* Nothing is saved yet. The response lists:
     - the API's title and description;
     - the server URL: the first entry of `servers`, or `host` and `basePath` for Swagger 2.0. The admin may change it;
     - one row per operation, with:
       - the tool name, from `operationId`;
       - the method and path;
       - the description, from `description`, else `summary`;
       - the parameters;
       - a hint: GET and HEAD are `read_only`, other methods `destructive`, as GPT Actions does. An `x-openai-isConsequential` value, when present, sets the hint instead;
     - warnings, for example "no description" or "skipped: multipart upload".

2. **Validation and parsing**
   - *Result:*
     - The document is validated as OpenAPI 2.0, 3.0, or 3.1 (openapi-spec-validator; owner, 2026-12-09).
     - Local `$ref`s are resolved at any depth. A reference cycle stops at a depth of 10 and becomes an open object.
     - External `$ref`s (to other files or URLs) are refused, so importing never makes the server fetch more URLs.
     - Swagger 2.0 `definitions`, `parameters`, and `consumes` are read directly; no separate conversion step.
   - An operation without an `operationId` gets one from the method and path: `get_orders_by_id` for `GET /orders/{id}`.

3. **What the model sees**
   - *Result:* Each tool's `parameters` is one JSON schema object:
     - path, query, and header parameters become properties by their names, with their types, descriptions, enums, defaults, and `required`;
     - a JSON request body (`application/json`) becomes a property `body` with the body's own schema. Keeping it apart avoids name clashes with parameters;
     - a form body (`application/x-www-form-urlencoded`) is handled the same way.
   - Not supported in this step: multipart and file uploads, cookie parameters, callbacks, and webhooks. Such operations are skipped with a warning.

4. **Save and choose operations**
   - *Input:* `POST /console/api/tool-imports` with:
     - the document;
     - the name and server URL;
     - the operations to keep;
     - the auth settings (example 6).
   - *Result:*
     - An identifier is made from the name, as for MCP servers, and every tool is named `<identifier>__<operationId>`. The same 64-character rule applies.
     - The document, the server URL, and the kept operations are stored. Credentials are encrypted.
     - The tools join the registry.
   - *Errors:*
     - an invalid document → `422 openapi_invalid`, with the validator's first messages;
     - no operations left → `422 openapi_no_operations`;
     - a server URL on a blocked address → `422 blocked_address`;
     - more operations than the limit → `422 openapi_too_many_operations`.

5. **Update a document**
   - *Input:* `PUT /console/api/tool-imports/{id}/preview` with a new document.
   - *Result:* A diff of operations: added, changed (by a hash of method, path, description, and parameters), and removed.
   - Saving applies it:
     - changed and removed tools are flagged on the apps that attached them (step 9 shows them);
     - added operations are not kept until the admin selects them.

6. **Auth**
   - *Input:* One of:
     - `none`;
     - `api_key`: a header or query parameter name, and the value;
     - `bearer`: a token;
     - `basic`: a user and password.
   - *Result:*
     - Values are stored encrypted, bound to the workspace and the import, and masked on read.
     - The value is added to every call, except for operations whose `security` is an empty list, which mark themselves public.
     - The model never sees credentials. A parameter with the same name as the auth header is removed from the model's schema.
   - OAuth for imported APIs is left out of this step and can reuse P3-03's flow later (owner, 2026-12-09).

7. **A call**
   - *Input:* The model calls `shop__getOrder {id: "A1"}`.
   - *Result:*
     - The URL is built from the server URL and the path, with path values percent-encoded so a value cannot change the path.
     - The request is sent through the guarded client, with the per-tool timeout and the download cap from P3-02.
     - The result is the status code and the body as text. JSON is pretty-printed; another text type is returned as it is; any other type gives `unsupported_content`.
     - A status of 400 or above is still returned to the model with its code, as for `http_request`.
     - Redirects follow the outbound policy. A redirect to a blocked address fails with `blocked_address`.
   - *Errors:* arguments that do not match the schema → `invalid_arguments`; network errors → `upstream_unavailable`.

### HTTP tools

8. **Define an HTTP tool**
   - *Input:* `POST /console/api/http-tools` with:
     - `name`;
     - `description` for the model;
     - `method`: GET, POST, PUT, PATCH, or DELETE;
     - `url`, with `{param}` placeholders allowed in the path and query;
     - `parameters`: each with a name, type (`string`, `number`, `integer`, `boolean`), description, required, and where it goes (`path`, `query`, `header`, or `body`);
     - fixed `headers`;
     - the same `auth` options as example 6.
   - *Result:*
     - The form is turned into a one-operation OpenAPI document and runs through the same validation, storage, and call path as an import. There is one executor and one set of tests for both.
     - The tool is named `http__<name>` (owner, 2026-12-09).
     - Body parameters are sent as a JSON object of the declared fields only. The model fills named fields and never writes a raw body, which avoids the free-form JSON problems reported by n8n users.
   - *Errors:*
     - a placeholder without a matching path or query parameter, or the other way round → `422 http_tool_invalid`;
     - a blocked URL → `422 blocked_address`.

### Apps as tools

9. **Offer an app as a tool**
   - *Input:* `POST /console/api/app-tools` with:
     - the app to call;
     - `run_as_role`: the role the call runs as;
     - a tool `name` and `description`, for example "Ask the HR policy assistant".
   - *Result:*
     - The tool takes one argument, `question` (string, required). It returns the called app's answer, followed by its sources as a numbered list of titles. Its name is `app__<name>`.
     - The called app must be in the same workspace. The calling app cannot offer itself.

10. **A call**
    - *Result:*
      - The called app runs its whole chat pipeline as `run_as_role`: its own prompt, model, knowledge (filtered by that role), and its own tools under its own policy. It runs in the same worker, inside the calling run, not through the queue.
      - Each call is a fresh conversation, with no memory of earlier calls, as `Agent.as_tool()` does (owner, 2026-12-09).
      - Only the calling app's model knows the user's conversation. The called app sees nothing but the `question` string, so the answer is only as good as that question.
        - The tool's description for the model tells it to write a complete question that stands on its own, without "it" or "that" pointing to earlier turns.
        - Since P3-01, history sent to the model holds only earlier questions and answers, not earlier tool results. In a later turn the calling model remembers what its answer said, not the called app's full reply. If that proves too little, replaying tool results in history (P3-01, "Not in this step") is the fix.
        - Keeping one hidden conversation per calling conversation was considered and left out: more state to store, and old turns can steer answers off course.
      - The called run is stored as its own run and message on the called app, linked to the calling run, so its usage and history stay with that app.
      - The calling run's stream shows only `tool_call_started` and `tool_call_finished` for the app tool, not the inner events.

11. **Loops, depth, and limits**
    - *Result:*
      - The depth of nested app calls is limited by an operator setting, with a suggested default of 2. A deeper call fails with `app_tool_depth_exceeded`.
      - An app already in the current chain of calls cannot be called again (`app_tool_loop`).
      - The nested run counts toward the calling run's timeout. Its tool calls count toward its own per-run limit.
    - A tool call inside the nested app that needs approval (step 7) is refused (owner, 2026-12-09) with `approval_not_supported_in_app_tool`. When the admin attaches such an app as a tool, step 6 warns about it. Pausing nested runs is left for later.

12. **Role of the caller**
    - *Result:* The nested run uses `run_as_role` only, never the end user's own roles. This lets a public widget reach an internal assistant through a narrow role that the admin chose on purpose.
    - Step 6's per-role policy still decides who may call the app tool at all.

### Implementation notes (OpenAPI imports and HTTP tools, items 1-8)

Choices made while coding:

- **References:** local `$ref`s are resolved by a small function of ours (depth limit 10). `jsonschema-path` still comes in through openapi-spec-validator. External `$ref`s are refused before validation, because the validator would otherwise try to fetch them.
- **Reserved identifiers:** `http`, `app`, and `mcp` cannot be an import's identifier. Identifiers never contain `__`, so `<identifier>__<tool>` names from different sources cannot collide.
- **Server URL check:** a URL whose host resolves to a denied address is refused when saved (`blocked_address`). A host that does not resolve yet is accepted, since every call is checked again.
- **HTTP tools:**
  - A query placeholder must use its own name (`?units={units}`). Fixed query values in the URL (`?v=2`) are sent with every call.
  - Fixed headers are stored encrypted with the auth and returned masked. Sending a masked value back keeps the stored one.
- **Upload:** the Admin UI reads an uploaded file and sends its text, so the API takes the document as text or a URL.
- **Limits:** the document size (`TOOL_IMPORT_MAX_DOCUMENT_BYTES`, 1 MB) and the operations per import (`TOOL_IMPORT_MAX_OPERATIONS`, 100) are operator settings. They are resource limits, not policy, and both the reference platform (`WORKFLOW_CALL_MAX_DEPTH`, `WORKFLOW_MAX_EXECUTION_TIME`) and n8n (`EXECUTIONS_TIMEOUT_MAX`) set such limits in the environment (owner, 2026-12-10).
- **Flagging changed tools on apps:** apps cannot attach tools until step 6. An update now returns the diff and replaces the kept operations; step 6 flags apps whose attached tools changed or disappeared.
- **More error codes:**
  - `openapi_too_large`;
  - `openapi_fetch_failed`;
  - `invalid_auth` (a missing key, token, or user);
  - `tool_import_not_found` (404);
  - `tool_name_taken` (409).

### Implementation notes (apps as tools, items 9-12)

- **Where nested runs live** (owner, 2026-12-10):
  - Offering an app as a tool creates a hidden deployment of a new kind, `app_tool`, on the called app, with one technical end user.
  - Nested runs are stored there, so the owner chain, usage per channel, and history work unchanged. Each message stores `parent_run_id`.
  - The deployment is never listed or editable through the deployment endpoints. Deleting the app tool deletes it, with its runs.
- **Depth and loops:**
  - Both are checked from the stored chain of `parent_run_id` links, not from memory.
  - The depth limit is the operator setting `APP_TOOL_MAX_DEPTH` (2), like the import limits.
- **Timeout:** an app tool call gets the run timeout (`CHAT_RUN_TIMEOUT_SECONDS`) instead of the per-tool 30 s, because it runs a whole chat run.
- **Fixed app:** the app of an app tool cannot change. Create a new tool instead, so earlier runs stay with their app.
- **Names:** accents are dropped from names (`Hỏi đáp nhân sự` → `app__hoi_dap_nhan_su`). A name with no Latin letters gets a short hash.
- **Approvals:** the refusal of approvals inside an app called as a tool (item 11) lands with approvals in step 7. Until step 6, no app has tools to approve.
- **More error codes:** `app_tool_failed` (the called app could not answer), `app_tool_invalid` (422), and `app_tool_not_found` (404).

## 3. Access and limits

- Only owners and admins create, edit, and delete imports, HTTP tools, and app tools. End users reach them only through an app's policy (step 6).
- Operator settings, with suggested defaults:
  - document size: 1 MB;
  - 100 operations per import;
  - nesting depth for apps as tools: 2.
- Every outbound call follows the operator's `OutboundPolicy`.

## 4. Not in this step

- OAuth for imported APIs (later, reusing P3-03).
- Multipart and file uploads, cookie parameters, callbacks, and webhooks.
- Approvals inside an app called as a tool.
- Admin-written code tools (P3's "Later").
- Attaching tools to apps and policy (step 6); Admin UI pages (step 9).

## 5. Open questions

- None (settled with the owner, 2026-12-09):
  - import by URL through the guarded client;
  - auth of none, API key, bearer, or basic, with OAuth later;
  - each app tool call is a fresh conversation;
  - approvals inside an app called as a tool are refused in this phase;
  - openapi-spec-validator with `jsonschema-path`;
  - the prefixes `http__` and `app__`.
