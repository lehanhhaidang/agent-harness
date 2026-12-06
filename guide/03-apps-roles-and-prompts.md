# Apps, Roles, and System Prompts

In Beso Harness, each **App** is an independent chatbot with its own embed code, allowed origins, model selection, end-user **Roles**, **System Prompts**, and attached **Knowledge Bases**.

## 1. Creating and Configuring an App

1. Go to **Apps → Create app** and enter a name.
2. On the app's settings page, you will see:
   - **Widget access:**
     - **App code:** The unique identifier used when embedding the widget (e.g., `6u71KdafzPrT`).
     - **Site key (`pk_...`):** The public key used for **anonymous** visitors. You can click **Rotate site key** (with type-to-confirm) to generate a new key; any website still using the old key will immediately lose anonymous access.
   - **General:**
     - **Allowed origins:** List one origin per line (for example, `http://localhost:8080` or `https://app.example.com`). Only pages on these origins can embed the widget.
     - **Provider & Model:** The default LLM for this app (for example, `OpenAI` + `gpt-4o-mini`).
   - **Host sign-in (JWT):** Configure `JWKS URL`, `Issuer`, `Audience`, and `Roles claim` (default `roles`) for signed-in users. See [04-connecting-the-widget.md](04-connecting-the-widget.md) for details.
   - **Anonymous visitors:** Toggle **Allow anonymous visitors** and choose which app role anonymous visitors receive.
3. Click **Save** (or blur auto-saving cards where enabled).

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

At the bottom of the app page, the **Usage** panel shows daily metrics (in UTC) over the last **7**, **30**, or **90** days, including totals for:
- Total messages and failed messages
- Input tokens, output tokens, and cache read/write tokens
