# P3-04: Custom tools: OpenAPI import, HTTP tools, and apps as tools

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Let admins create tools without code: by importing an OpenAPI or Swagger document, by defining an HTTP tool in the Admin UI, or by offering another app as a tool. ([P3 step 4](../phases/P3.md#4-custom-tools-openapi-import-http-tools-and-apps-as-tools)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis.

- Import: paste or upload OpenAPI 3.0/3.1 or Swagger 2.0 (JSON or YAML); each operation becomes a tool (name from `operationId`, description from summary and description, parameters from path, query, header, and body schemas); the admin picks which operations to keep.
- Credentials per import: none, API key (header or query, name chosen), or bearer token; stored encrypted, masked on read.
- HTTP tool: name, description, method, URL template with `{param}` placeholders, a parameter list (name, type, description, required, where: path, query, header, body), static headers, and the same auth options.
- Every call goes through the guarded client; servers on blocked addresses are refused at import and at call; responses are cut to the result size limit.
- App as a tool: the admin picks an app and the role it runs as, a tool name, and a description; the tool takes a `question` and returns the app's answer (and its sources as text); the call runs that app's full chat pipeline as that role, so its knowledge access and prompt apply; nested app calls are limited (suggested depth 2) to avoid loops; usage is recorded on the called app.
- Changing an imported document re-imports and shows added, changed, and removed operations before saving.

## 3. Access and limits

- Owners and admins create and configure tools; which roles may call them is set per app (step 6).

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- Check how the reference platform parses OpenAPI (`core/tools/utils/parser.py`) and which library to reuse for OpenAPI validation.
