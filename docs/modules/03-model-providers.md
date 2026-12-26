# 3. Model providers

## What it does

Connects the workspace to AI models. An admin saves a key once, and agents, workflows, search, and evaluation all use it.

| Kind of model | Built-in providers |
|---|---|
| Chat | OpenAI, OpenRouter, Anthropic (not tested with a real key), any OpenAI-compatible address |
| Embedding | OpenAI, OpenRouter, any OpenAI-compatible address |
| Rerank | OpenRouter, any address with a Cohere-compatible `/rerank` |

**Main features**

- Test a key before using it. Saved keys are shown masked.
- Several custom providers side by side, for example a local server and a hosted one.
- One default embedding model per workspace for new knowledge bases.
- The context window of each model is detected and can be corrected.
- **Lent models:** the system admin gives a workspace a fixed list of models without showing the key or the real vendor.

**Not supported yet:** several keys per provider, automatic fallback to another model, and cache statistics.

## Technology and techniques

| Need | What we use | Why |
|---|---|---|
| Calling models | Pydantic AI providers behind a thin plugin | One interface for chat, tools, and usage |
| Forms | Each plugin declares its fields in a manifest | A new provider needs no new screen |
| Keys | Encrypted per workspace and provider | See [Platform](01-platform.md) |
| Errors | Grouped into kinds such as `auth`, `rate_limit`, `quota`, `unavailable` | Callers know whether trying again can help |
| Lent models | The workspace stores only an alias, resolved at every call | The key or vendor can change without editing an agent |
| Hiding the vendor | Provider errors are reduced to their kind | The text could name the real model or part of a key |
| Token quota | Checked before each call, recorded after it | The last call may pass the limit slightly |
| Context window | Admin's number, then the provider's list, then a library table, then 32,768 | An unknown model gets a safe small value |

## Where the code is

`api/providers/{model,embedding,rerank}/`, `api/providers/managed.py`, `api/services/providers/`, `api/services/managed_models/`, `web/src/features/providers/`. User guide: [model providers](../../guide/02-model-providers.md).

## Before you change it

### Must stay true

| Rule | Where it lives |
|---|---|
| A plugin never reads settings or the database; it is given decrypted credentials | `services/providers/contracts.py` |
| A saved key is never returned, only a masked form | `services/providers/credentials.py` |
| A saved secret is sent only to the address it was entered for. Mark a form's address fields with `is_address`; code with its own form uses `same_address` | `merge_and_validate` |
| The real vendor, model, address, and key behind a lent model never reach the workspace, errors included | `providers/managed.py` |
| Every use of a lent model is checked against the monthly tokens and counted; rerank reports no tokens, so it adds none | `providers/managed.py` |
| Provider failures become a `ProviderErrorKind`; callers never read a vendor's text | `providers/model/base.py` |
| A lent embedding model does not change what it points to while a knowledge base uses it | `services/system/models.py` |

### What changes together

**A new provider**

1. A plugin with a manifest in `providers/model/`, `providers/embedding/`, or `providers/rerank/`.
2. Its registration in `providers/registry.py`.
3. The translation of its errors, and token usage in the common format.
4. Nothing in the web app: the form is drawn from the manifest.

| When you | Also change |
|---|---|
| Add a way to call a model | Check that lent models are counted there too |
| Add a `ProviderErrorKind` | The places that decide whether to try again, and the texts in `en` and `vi` |
| Change how a context window is found | `services/providers/windows.py`; the memory of every agent depends on it |

### Tests to run

```bash
# in api/
uv run pytest tests/unit/providers tests/unit/services/providers
uv run pytest tests/integration/controllers/test_console_providers.py tests/integration/controllers/test_managed_models.py   # needs Docker

# in web/
pnpm vitest run src/features/providers src/features/system-admin
```

### Already considered

| Idea | Decision |
|---|---|
| A price list shipped with the code | Refused. Prices change; an admin would enter them |
| Fallback after an `auth` or `invalid_request` error | Refused in the plan. Another model would hide the real problem |
| Choosing a model by question difficulty | Put off until measurements show a need |

## Sources

| Source | What we took |
|---|---|
| [Pydantic AI: models](https://pydantic.dev/docs/ai/models/overview/) | Provider support behind one interface |
| [OpenRouter](https://openrouter.ai/docs) | Many vendors behind one key, and context sizes from its model list |
| An established open-source LLM app platform and RAGFlow (read in their source) | A default embedding model per workspace |
| LangBot (read in its source) | Testing an embedding model with a real call |

**Our own choices:** lent models as an ordinary provider, so no other module needs to know about them.
