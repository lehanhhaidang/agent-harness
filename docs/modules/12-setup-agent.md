# 12. Setup Agent

## What it does

A built-in assistant in the Admin UI. An owner or admin says what they want, for example "make a support chatbot for my shop", and it creates the agent, prompt, knowledge base, and widget step by step. It also answers questions from the user guide.

- With no model available, it shows a fixed welcome form to enter a provider key.
- It asks before it changes something, and always before something reaches real users.
- Everything it does is in the audit log under the admin's name.
- Admins can turn it off or choose its model. Nothing else about it can be edited.

**It never** deletes anything, manages members, shows a key, or changes itself.

**Not supported yet:** uploading documents in the chat. It links to the knowledge base page instead.

## Technology and techniques

| Need | What we use | Why |
|---|---|---|
| Changing the workspace | Tools that call the same use cases as the Admin UI | One set of rules and checks |
| Rights | The admin is looked up again on every call | It can never do more than the person chatting |
| Confirmation | Tools are grouped as read, change, sensitive, or form | The server decides what must ask, not the model |
| Provider keys | A form with a secret field | The key never reaches the model |
| Its knowledge | The user guide, searched by keywords | Works before any embedding model is set |
| Updates | Each release replaces its prompt, tools, and guide | Every workspace has the current version |

## Where the code is

`api/services/{setup_agent,admin_tools}/`, `api/providers/tool/admin.py`, `api/adapters/setup_agent/`, `web/src/features/setup-agent/`. User guide: [the Setup Agent](../../guide/13-setup-agent.md).

## Before you change it

### Must stay true

| Rule | Where it lives |
|---|---|
| It acts only as the person chatting, looked up again on every call | `services/admin_tools/contracts.py` |
| It has no tool that deletes, manages members, or shows a secret | `providers/tool/admin.py` |
| It can never change itself | `services/admin_tools/service.py` |
| No admin list or route reaches it or its guide | `apps.managed`, `knowledge_bases.managed` |
| An update overwrites everything except whether it is on and its model | `services/setup_agent/service.py` |

### What changes together

| When you | Also change |
|---|---|
| Add an admin tool | Its group (`READ`, `CHANGE`, `SENSITIVE`, or `FORM`), the shipped prompt, and the guide |
| Change a page in `guide/` | Nothing else. The next release indexes the changed page again |
| Change a screen of the Admin UI | The guide; the Setup Agent answers from it |
| Change a use case that a tool calls | The tool gets the same rules, because it calls the same code |

### Tests to run

```bash
# in api/ (needs Docker)
uv run pytest tests/integration/controllers/test_setup_agent.py tests/integration/controllers/test_admin_tools.py

# in web/
pnpm vitest run src/features/setup-agent
```

### Already considered

| Idea | Decision |
|---|---|
| Letting admins edit or copy it | Refused. Each release must be able to replace it |
| Entering a key in the chat | Refused. A form with a secret field is used |
| Letting any agent use the admin tools | Refused. They work only for a signed-in admin in the Admin UI |

## Sources

| Source | What we took |
|---|---|
| [Hermes Agent quickstart](https://hermes-agent.nousresearch.com/docs/getting-started/quickstart) | First choose a provider, enter a key, then confirm with a real chat |
| [MCP tool annotations](https://blog.modelcontextprotocol.io/posts/2026-03-16-tool-annotations/) | Reading runs at once, risky actions ask first |
| [MCP elicitation](https://modelcontextprotocol.io/specification/latest/client/elicitation) | Never asking for a secret through the model |
| Microsoft Copilot Studio | Building an agent by chatting |

**Our own choices:** the four tool groups, no delete tool at all, and an assistant that cannot change itself.
