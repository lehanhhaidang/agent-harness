# Model Providers

A chatbot needs an AI provider to answer, and a knowledge base needs one to understand the meaning of documents (embeddings). You save the provider's API key once, on **Model providers**, and every agent and knowledge base in the workspace can use it.

## Supported providers

- **OpenAI:** chat models and embedding models.
- **OpenRouter:** chat models from many vendors, and embedding models.
- **Anthropic:** listed, but not yet tested with a real key.

## Connecting a provider

1. Open **Settings > Model providers**.
2. Click **Configure** on the provider.
3. Enter the **API key**. For OpenAI you can also set a base URL to use an OpenAI-compatible server; leave it empty for OpenAI itself. When you change the base URL later, enter the key again: a saved key is not sent to a new address.
4. In **Model for the connection test**, enter a model name the key can use, for example `gpt-4o-mini`, and click **Test connection**. This sends one tiny request. You can test before saving.
5. Click **Save**.

Keys are encrypted before they are stored and are always shown masked afterwards. When you edit a provider later, leave the masked key as it is to keep the stored one.

Deleting a provider's credentials makes every agent and knowledge base that uses it stop working until new credentials are saved.

## Models provided to you

If whoever runs the server lends models to your workspace, a provider named **Agent Harness** appears at the top of the list, marked **Provided**. It needs no key. Choose its models wherever a model is chosen; the list itself cannot be changed. If such a model stops answering, the workspace may have used up its tokens for the month: ask the person who runs the server.

## What the test results mean

| Result | What to do |
|---|---|
| The connection works. | Nothing: the key and model are fine. |
| The provider rejected the key. | The key is wrong, expired, or revoked. Create a new key at the provider. |
| The provider is rate limiting requests. Try again later. | Wait a moment and test again. |
| The account has no quota or credit left. | Add credit or raise the spending limit at the provider. |
| The provider rejected the request. Check the model name. | The model name is misspelled or not available to this key. |
| The provider could not be reached. | Network problem or a wrong base URL. |
| This address is not allowed: it points to a private or internal network. | The base URL points inside the server's network, which is blocked for safety. The operator can allow specific addresses. |

## Context window

The context window is how many tokens a model accepts at once. It limits how much of a conversation an agent can remember (see [03-agents-and-prompts.md](03-agents-and-prompts.md)). Agent Harness detects it for most models of the built-in providers. Click **Edit** on a connected provider and choose a model under **Context window** to see the number.

Enter a number yourself when the page says **Not detected**, which is always the case for custom providers, or when the detected number is wrong. Until you do, 32,768 tokens are assumed. If a server you run yourself (Ollama, vLLM) is set to a smaller window, enter that smaller number. Clear the field to go back to the detected number.

## Embeddings use the same key

You do not enter a separate key for embeddings. When a knowledge base uses OpenAI or OpenRouter for embeddings, it uses the key saved here. See [08-knowledge-bases.md](08-knowledge-bases.md).

### Default embedding model

New knowledge bases start with the model under **Default embedding model** on this page.

- **Automatic** uses the first connected provider that has a suggested embedding model. It is not tested. Without one, new bases are searched by keywords only.
- To choose one yourself, pick the provider and model and click **Test and save**. This sends one tiny request. If it fails, nothing is saved and the reason is shown.
- If its key is deleted later, new bases go back to **Automatic** until the provider is connected again.

Existing knowledge bases do not change; change theirs on their **Settings** page.

## Where a model is chosen

- **Agent model:** on the agent's **Model** page.
- **Embedding model:** on the knowledge base's **Settings** page.

If a provider is not connected, the agent shows **Connect provider →**, which opens this page.
