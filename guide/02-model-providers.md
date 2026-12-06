# Model Providers

Before a chatbot can answer questions or generate embeddings for a Knowledge Base, you must configure at least one model provider in the Admin UI.

## Supported Providers

Currently tested and supported:
- **OpenAI** (chat models and embeddings)
- **OpenRouter** (chat models and embeddings via `/api/v1/embeddings`)

*(An Anthropic plugin is also included in the codebase but is marked untested until an API key is configured.)*

## Adding and Testing a Provider Key

1. In the Admin UI, open **Model providers** from the top bar.
2. Click **Configure** (or **Edit**) on **OpenAI** or **OpenRouter**.
3. Enter your **API key**.
   - Keys are encrypted before being stored in the database and are always shown masked (`••••`) afterward.
   - When editing other fields later, leave the masked key unchanged to keep the existing key.
4. **Base URL** (optional, OpenAI): Leave blank for standard OpenAI, or enter an OpenAI-compatible server URL. *(Note: Custom URLs are checked against SSRF rules—private/internal addresses are blocked unless explicitly allowed by the server operator.)*
5. **Model for the connection test:** Enter a valid model name (for example, `gpt-4o-mini`) and click **Test connection**.
   - This sends a tiny test request (only a few output tokens) to verify the key and model work. You can test before saving.
6. Click **Save**.

> **Warning:** If you click **Delete** on a provider, any apps or Knowledge Bases using that provider will stop answering until reconfigured.

## Understanding Test Connection Results

| Message | Meaning |
|---|---|
| `The connection works.` | Your API key and model name are valid and reachable. |
| `The provider rejected the key` | The API key is incorrect, expired, or revoked. |
| `rate limiting` | The provider is rate-limiting requests; wait a moment and try again. |
| `no quota or credit left` | Your provider account has run out of credits or hit its spending limit. |
| `Check the model name` | The model name is misspelled or unavailable for your key. |
| `could not be reached` | Network error, invalid Base URL, or the address was blocked by SSRF protection. |

## How Embeddings Share Provider Keys

You do **not** enter separate API keys for embeddings. When you create a Knowledge Base and choose **OpenAI** or **OpenRouter** as the embedding provider, Beso Harness automatically reuses the encrypted credentials you saved under **Model providers**.
