# 4. Agents and chat

## What it does

An **agent** is one prompt, one model, its knowledge, and its tools. The same agent can answer on a website, in Telegram, in a workflow, or for another agent.

**One message:** the API stores the question and queues a run → a worker loads the conversation, searches knowledge, calls the model and its tools → the answer streams back while it is written.

**Main features**

- Prompt with draft, publish, and history, and a playground to try the draft.
- Streaming answers with stop and reconnect.
- Conversation memory with a token budget and automatic summaries.
- A readiness checklist that names what still blocks a working chat, with a link to fix it.
- A read-only view of real conversations for admins, and token usage per day.
- Deleting an agent is refused while something uses it, and the places are listed.

**Not supported yet:** showing files or images to the model, memory across conversations, and permissions per end user.

## Technology and techniques

| Need | What we use | Why |
|---|---|---|
| Agent loop | Pydantic AI, run inside a Celery worker | The model can call tools several times before answering |
| Streaming | Server-Sent Events, relayed from Redis Streams | Works through ordinary HTTP |
| Reconnect | `Last-Event-ID` and a stored event stream | Nothing is lost or shown twice |
| Stop | A flag in Redis that the worker checks | The browser does not need to reach the worker |
| Prompt variables | Simple `{{name}}`, without conditions or loops | A missing value becomes empty text, never a placeholder |
| Memory budget | 32,000 tokens suggested, never above half of the model's window | Long chats keep working and cost stays bounded |
| Long chats | A summary written after the answer, at 80% of the budget | Nobody waits for it |
| Earlier tool results | Kept, each cut to 4,000 characters | Follow-up questions work without calling again |
| Earlier search results | Not kept; knowledge is searched again | Current settings always apply |
| Prompt too long | One retry with a quarter of the budget | Recovers when the estimate was wrong |
| Runaway tool use | At most 10 tool calls per run, then the model must answer | Prevents endless searching |
| Untrusted text | Documents and tool results are wrapped in marked blocks | They are data, not instructions |

## Where the code is

`api/services/apps/`, `api/services/chat/`, `api/adapters/agent_runtime/`, `api/domain/prompts/`, `api/services/readiness/`, `web/src/features/{apps,prompt,conversations,usage}/`. Stream contract: [chat streaming](../../docs/CHAT_STREAMING.md). User guide: [agents and prompts](../../guide/03-agents-and-prompts.md).

## Before you change it

### Must stay true

| Rule | Where it lives |
|---|---|
| Every run ends with exactly one closing event, also when the worker fails | `services/chat/service.py` |
| The API never calls a model for a chat; the run happens in a worker | `controllers/widget/chat.py`, `tasks/chat.py` |
| Clients ignore event types they do not know | `docs/CHAT_STREAMING.md` |
| Who asks comes from the stored run, never from the chat text | `_requester` in `services/chat/service.py` |
| Results of knowledge tools are never carried into later turns | `KNOWLEDGE_TOOLS` in `services/chat/memory.py` |
| Stored messages never change when a conversation is summarized | `services/chat/compaction.py` |
| Untrusted text cannot open or close its marking tags | `domain/prompts/` |
| Conversations of hidden deployments never show in the admin's list | `HIDDEN_DEPLOYMENT_KINDS` |

### What changes together

| When you | Also change |
|---|---|
| Add or change a stream event | `services/chat/events.py`, `docs/CHAT_STREAMING.md`, and `chat-reducer.ts`; also `/v1` and channels if they need it |
| Add something that can use an agent | The deletion check in `services/apps/deletion.py`, or deleting the agent leaves a broken link |
| Add a readiness check | `services/readiness/`, `GROUP_OF` in `app-readiness.tsx`, and the texts |
| Add a hidden deployment kind | `HIDDEN_DEPLOYMENT_KINDS`, or admins will see it |
| Change how history is sent | Test it in the format of every provider: `test_history_formats.py` |
| Change the summary | Keep the shares in `memory.py` in balance, or every answer starts a new summary |

### Tests to run

```bash
# in api/
uv run pytest tests/unit/services/chat tests/unit/services/apps tests/unit/domain/prompts tests/unit/adapters/test_pydantic_ai_runner.py tests/unit/adapters/test_history_formats.py
uv run pytest tests/integration/controllers/test_widget_chat.py   # needs Docker

# in web/
pnpm vitest run src/features/chat-widget src/features/apps src/features/conversations src/features/prompt
```

### Already considered

| Idea | Decision |
|---|---|
| Roles for end users inside an agent | Removed. Different audiences get different agents; permissions may return as their own module |
| Keeping a fixed number of turns | Replaced by a token budget |
| Summarizing before the answer | Refused. The person would wait for it |
| Conditions and loops in prompts | Put off |
| One prompt shared by a whole group chat | Put off until there is a real use |

## Sources

| Source | What we took |
|---|---|
| [Pydantic AI](https://pydantic.dev/docs/ai/models/overview/) and `pydantic-ai-harness` | The agent loop, and summarizing older turns |
| [Server-sent events](https://html.spec.whatwg.org/multipage/server-sent-events.html) | Streaming and `Last-Event-ID` |
| [LangBot](https://github.com/langbot-app/LangBot) | A token budget, a stored summary per conversation, one retry when a prompt is too long |
| An established open-source LLM app platform (read in its source) | Draft and publish for prompts, clearing tool results, the conversation log |
| [Spotlighting](https://arxiv.org/abs/2403.14720) | Marking untrusted text as data |

**Our own choices:** a budget in tokens instead of a share of the window, and summarizing after the answer instead of before it.
