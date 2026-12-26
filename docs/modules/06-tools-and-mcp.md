# 6. Tools and MCP

## What it does

Tools let an agent do more than talk: search the web, call an API, run code, or start a workflow. All tools share one registry, so permission, approval, and logging work the same for each.

| Source | Examples |
|---|---|
| Built in | Time, math, web page, HTTP request, web search (Tavily, Brave, SearXNG), Wikipedia, email, knowledge search, asking the user |
| Code | `run_code`: the model writes Python and runs it in a sandbox |
| MCP servers | Any server over Streamable HTTP; a short list of known ones (Atlassian, GitHub, Linear, Notion) |
| OpenAPI import | Every operation of an OpenAPI 3.0, 3.1, or Swagger 2.0 document |
| HTTP tool | One request described in a form |
| Agent as a tool | Another agent answers one question |
| Workflow as a tool | Starts a workflow, with or without waiting for its result |

For each agent, an admin sets every tool to **allow**, **approval**, or **blocked**, with an optional rate limit. A new tool starts with approval.

**Not supported yet:** MCP servers started as local processes, and offering an agent as an MCP tool. Workflows can be offered; see [Workflows](10-workflows.md).

## Technology and techniques

| Need | What we use | Why |
|---|---|---|
| MCP | The official Python SDK on our guarded HTTP client | An admin's URL cannot reach internal addresses |
| MCP sign-in | OAuth 2.1 with PKCE, discovery, and token refresh | Required by the MCP specification |
| Changed MCP tools | A hash of each approved name, description, and schema | A tool that changes after approval is blocked until reviewed |
| OpenAPI | `openapi-spec-validator`; references to other files are refused | Reading a document never fetches anything |
| Tool names | `<source>__<tool>`, at most 64 characters | Names from two sources cannot collide |
| Running code | Pydantic Monty in a separate container, or E2B in the cloud | Model-written code never runs next to the database or keys |
| Math | `simpleeval`, never `eval` | Only listed operators exist |
| Reading web pages | `trafilatura` | Keeps the main text and drops menus |
| Tool results | Marked as data and cut to 20,000 characters | One tool cannot give orders or fill the prompt |
| Loops | The chain of agents and workflows is read from stored runs and has a depth limit | Two agents cannot call each other forever |

## Where the code is

`api/services/{tools,tool_policy,mcp,sandbox}/`, `api/providers/{tool,sandbox}/`, `api/adapters/{mcp,openapi}/`, `api/domain/tools/`, `api/sandbox_service/`, `web/src/features/{tools,app-tools}/`. User guide: [tools](../../guide/11-tools.md).

## Before you change it

### Must stay true

| Rule | Where it lives |
|---|---|
| A run is given only tools that an admin attached and did not block | `services/tool_policy/run.py` |
| An MCP tool runs only while its definition matches the approved one | `domain/tools/mcp_pinning.py` |
| `read_only` and `destructive` are hints; they never decide whether to ask | `ToolHints` |
| Model-written code never runs in the API or a worker | `services/sandbox/` |
| A tool returns an error instead of raising | `ToolOutcome` |
| Credentials never reach the model or a tool's result | `providers/tool/openapi_caller.py` |
| Changing a label never changes the name the model uses; agents hold a tool by that name | `domain/tools/naming.py` |

### What changes together

| When you | Also change |
|---|---|
| Add a built-in tool | A plugin in `providers/tool/`, its registration in `providers/registry.py`, the texts, and the guide |
| Add a source of tools | `ToolSource`, a provider of tools in the registry, a page in the web app, and the deletion check |
| Add a tool that sends or changes something | The `destructive` hint, and the call's idempotency key when the service accepts one |
| Add a tool that finds its own earlier work | Mark it `repeatable`, so a lost worker does not leave an unknown result |
| Change a tool's description or arguments | Agents show it as changed until an admin saves it again |
| Update Monty | Its note for the model; a test compares the note with the real interpreter |

### Tests to run

```bash
# in api/
uv run pytest tests/unit/providers/tools tests/unit/providers/sandbox tests/unit/services/tools tests/unit/services/tool_policy
uv run pytest tests/unit/services/mcp tests/unit/adapters/mcp tests/unit/adapters/openapi tests/unit/domain
uv run pytest tests/integration/controllers/test_app_tools.py tests/integration/controllers/test_mcp_servers.py   # needs Docker

# in web/
pnpm vitest run src/features/tools src/features/app-tools
```

### Already considered

| Idea | Decision |
|---|---|
| `mcp-run-python` for running code | Ruled out. The project was archived, and its sandbox could be escaped |
| A Docker sandbox started by the worker | Refused. It needs the Docker socket, which gives control of the host |
| The MCP support of Pydantic AI | Not used. It would bypass our review and marking of results |
| Letting the model write a raw JSON body | Refused. Named fields work better |
| Trusting MCP annotations | Refused. The server writes them |

## Sources

| Source | What we took |
|---|---|
| [Model Context Protocol](https://modelcontextprotocol.io) and its [authorization rules](https://modelcontextprotocol.io/specification/latest/basic/authorization) | The tool protocol and sign-in |
| [mcp-scan](https://explorer.invariantlabs.ai/docs/mcp-scan) | Pinning tool definitions by hash |
| [Claude: managing tool access](https://support.claude.com/en/articles/13730515-manage-claude-s-tool-access) | Three modes per tool |
| [OpenAI GPT Actions](https://developers.openai.com/api/docs/actions/production) | One tool per OpenAPI operation |
| [Pydantic Monty](https://pydantic.dev/docs/monty/), [E2B](https://e2b.dev/docs) | Running Python in isolation |
| [n8n](https://docs.n8n.io/) | Running code apart from the workers, and named fields instead of free JSON |
| [trafilatura](https://github.com/adbar/trafilatura), [openapi-spec-validator](https://github.com/python-openapi/openapi-spec-validator), [SearXNG](https://docs.searxng.org/dev/search_api.html) | Libraries and services in use |
| An established open-source LLM app platform (read in its source) | Values set by the admin apart from values filled by the model |

**Our own choices:** asking for review again when an MCP tool changes, and one registry for every source.
