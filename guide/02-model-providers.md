# Model Providers

A chatbot needs an AI provider to answer, and a knowledge base needs one to understand the meaning of documents (embeddings). You save the provider's API key once, on **Model providers**, and every agent and knowledge base in the workspace can use it.

## Supported providers

- **OpenAI:** chat models and embedding models.
- **OpenRouter:** chat models from many vendors, and embedding models.
- **Anthropic:** listed, but not yet tested with a real key.

## Connecting a provider

1. Open **Model providers** in the sidebar.
2. Click **Configure** on the provider.
3. Enter the **API key**. For OpenAI you can also set a base URL to use an OpenAI-compatible server; leave it empty for OpenAI itself.
4. In **Model for the connection test**, enter a model name the key can use, for example `gpt-4o-mini`, and click **Test connection**. This sends one tiny request. You can test before saving.
5. Click **Save**.

Keys are encrypted before they are stored and are always shown masked afterwards. When you edit a provider later, leave the masked key as it is to keep the stored one.

Deleting a provider's credentials makes every agent, role, and knowledge base that uses it stop working until new credentials are saved.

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

## Embeddings use the same key

You do not enter a separate key for embeddings. When a knowledge base uses OpenAI or OpenRouter for embeddings, it uses the key saved here. See [08-knowledge-bases.md](08-knowledge-bases.md).

## Where a model is chosen

- **Agent model:** the default for the whole agent, on the agent's **Model** page.
- **Role model:** optional, on a role's page, to give one role a different model.

If a provider is not connected, the agent shows **Connect provider →**, which opens this page.
