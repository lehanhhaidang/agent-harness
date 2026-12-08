# Troubleshooting and FAQ

Quick answers for common issues when setting up the Admin UI, connecting the widget, or indexing Knowledge Bases.

## Widget & Connection Errors

Start with the app's **Overview**: its readiness checks name what blocks a working chat and link to the fix. In the Admin UI's own assistant, a `not configured` answer also links there.

| Message Shown in Widget | Cause & How to Fix |
|---|---|
| `This chat is not set up yet` | The user's role has no **published** prompt (only a draft exists), or the app/role has no model or provider key configured. Open the role in the Admin UI and click **Publish**. |
| `The assistant is unavailable right now` | The LLM provider returned an error, ran out of quota, or has a bad API key. Check **Model providers → Test connection**. |
| `This chat cannot be used on this site` | Your website's origin is missing from the widget deployment's **Allowed origins** (**Deployments → Manage → Setup**) (check `http` vs `https`, `localhost` vs `127.0.0.1`, and port number). |
| `Sign in on this site to use the chat` | **Allow anonymous visitors** is off (or `siteKey` is wrong) and no `getHostToken` function was provided in `BesoChat.init()`. |
| `Your sign-in has expired` | The host JWT failed verification: expired `exp`, mismatched `iss`/`aud`, bad signature, or the `api` container cannot reach your **JWKS URL**. *(With `devhost` in Docker, use `http://devhost:8080/.well-known/jwks.json`, not `localhost:8080`.)* |
| `Your account cannot use this chat` | None of the role names in the JWT's `roles` claim match a role created on the App. |
| `This chat does not exist` | The `appCode` in `BesoChat.init()` is incorrect. |

## Knowledge Base & Document Issues

- **Scanned PDF fails with a "no text layer" error:** The Built-in reader only extracts selectable text. Start `--profile unstructured` (best for Vietnamese, English, Chinese, and Japanese scans) or `--profile docling`, set `UNSTRUCTURED_API_URL` or `DOCLING_SERVE_URL` in `docker/.env`, restart `api` and `worker`, and select that reader in the Knowledge Base settings.
- **Garbled Vietnamese text / legacy font warning:** The document uses legacy VNI or TCVN3 font encoding. Convert/re-save the file as Unicode (UTF-8) and re-upload.
- **Search returns no results for a user:**
  1. Check **Knowledge Base → Settings → Access** and **Documents → Roles**—new Knowledge Bases grant access to nobody by default.
  2. Check if the App's **Score threshold** is set too high.
  3. Test the exact question and role in **Knowledge Base → Retrieval test**.
- **Document stuck in `queued`:** Click **Re-index** on the document in the Documents tab.
- **4096-dimension embedding models rejected:** `pgvector` HNSW indexes support up to `4000` dimensions (`halfvec`). Choose an embedding model with `4000` or fewer dimensions (for example, `text-embedding-3-small` at `1536`).
- **Large document fails on OpenRouter embeddings:** Very long chunks/batches can exceed a `32k` `max_model_len` on some upstream OpenRouter models; try a smaller batch or standard OpenAI embeddings.

## Admin UI & Setup Issues

- **Setup rejects my email:** Reserved domains like `.test` or `.local` are not accepted; use `@example.com` or a real domain.
- **Prompt variable `{{name}}` is blank:** User variables require the `user.` prefix: use `{{user.name}}`, `{{user.id}}`, `{{user.email}}`, or `{{user.role}}`.
- **Blank widget right after rebuilding Docker:** Wait a few seconds for the `web` container to finish starting (`docker compose ps`) and reload the page.
- **Lost `BESO_SECRET_KEY` or deleted `harness-storage` volume:** Previously saved provider keys cannot be decrypted. Re-enter and save your keys in **Model providers**.

## Quick Diagnostic Commands

```bash
# View API and worker logs
docker compose -f docker/docker-compose.yaml logs -f api worker

# View web (Admin UI & widget) logs
docker compose -f docker/docker-compose.yaml logs -f web

# Check service health
docker compose -f docker/docker-compose.yaml --profile dev ps
```
