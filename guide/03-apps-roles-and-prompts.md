# Apps, Roles, and System Prompts

In Beso Harness, each **App** is an independent chatbot with its own embed code, allowed origins, model selection, end-user **Roles**, **System Prompts**, and attached **Knowledge Bases**.

## 1. Creating and Configuring an App

1. Go to **Apps → Create app** and enter a name. The app opens on its **Overview**.
2. Each app has its own navigation:
   - **Overview:** the app's **readiness**: every check a working chat needs (a model for each role, published prompts, knowledge a role can read, deployments that let people in), each with a **Fix** link. The badge "Ready" or "N to fix" also appears on every app page and in the app list.
   - **Roles & prompts:** roles, with the model each one really uses and the deployments that give it (see below).
   - **Model:** the app's default provider and model (for example, `OpenAI` + `gpt-4o-mini`). Choosing a provider that is not connected shows **Connect provider →**.
   - **Knowledge:** the knowledge bases the app searches, each showing which of its roles can read it.
   - **Deployments:** how people reach the app: widgets, standalone pages, the headless API, and the Admin UI assistant. Widget settings (allowed origins, anonymous visitors, host sign-in, site key) live on each widget deployment. See [04-connecting-the-widget.md](04-connecting-the-widget.md).
   - **Usage** and **Settings** (the app's name).
3. Settings save on their own when you leave a field or change a choice.

## 2. Managing Roles

Roles let you give different types of end users (for example, `guest`, `customer`, `hr`, `sales`) different prompts, different models, and different Knowledge Base permissions.

1. In your app's **Roles** section, enter a role name using lowercase letters, digits, hyphens, or underscores (`a-z`, `0-9`, `-`, `_`) and click **Add role**.
2. **Important rules:**
   - Every role you want to use **must have a published prompt**. If a user signs in with a role that has no published prompt, the widget shows `This chat is not set up yet` rather than falling back to another role's prompt.
   - You cannot delete a role while it is assigned as the app's **Anonymous role**—switch the anonymous role to another role first.

## 3. Writing and Publishing System Prompts

Click any role name to open its prompt editor:

- **Model override (optional):** Leave the provider blank to use the app's default model, or select a specific provider and model for this role.
- **Draft → Publish → History workflow:**
  - **Save draft:** Saves your work in progress. Live widget users **never** see unpublished drafts.
  - **Publish:** Saves and publishes an immutable version (`v1`, `v2`, …) that live users immediately receive.
  - **History → Restore to draft:** Copies an older published version back into your draft so you can review or tweak it before clicking **Publish** again.

### Available Prompt Variables

The prompt editor lists supported `{{variable}}` placeholders below the text box:

| Variable | When It Has a Value |
|---|---|
| `{{user.role}}` | Always populated with the caller's active role name |
| `{{user.id}}` | Signed-in JWT user's `sub` (subject) claim |
| `{{user.name}}` | Signed-in JWT user's `name` claim (if included in the token) |
| `{{user.email}}` | Signed-in JWT user's `email` claim (if included in the token) |
| `{{knowledge}}` | Places the retrieved Knowledge Base chunks at this exact spot in the prompt (if omitted, chunks are appended after the prompt) |

If a variable is missing (for example, `{{user.name}}` for an anonymous visitor), it is replaced with an empty string. Always include the `user.` prefix—writing `{{name}}` will render as empty.

## 4. Usage Statistics

The app's **Usage** page shows daily metrics (in UTC) over the last **7**, **30**, or **90** days, including totals for:
- Total messages and failed messages
- Input tokens, output tokens, and cache read/write tokens
