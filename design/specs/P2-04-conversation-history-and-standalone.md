# P2-04: Conversation history and `standalone` chat page

## 1. Goal

Add end-user conversation list, message history, and delete endpoints strictly isolated by `(workspace_id, app_id, deployment_id, end_user_id)`, add a toggleable conversation switcher to the widget (`history_enabled`, on by default), and build the full-page standalone chat surface at `/s/{deployment_code}` supporting both **Public** (anonymous role) and **Private** (Agent Harness workspace account sign-in with `owner`/`admin` role mapping) modes ([P2 step 4](../phases/P2.md#4-conversation-history-and-standalone-chat-page)).

## 2. Behavior

Sources: conversation list (`ORDER BY updated_at DESC, id DESC`), message history reload, and deletion modeled on established chat platforms (`Open WebUI`, `Intercom Messenger`); slide-over conversation drawer inside narrow widget frames modeled on `Intercom Messenger`; responsive full-page sidebar chat layout modeled on `Open WebUI` / `ChatGPT`; strict relative-path `?next=` validation (`startsWith("/") && !startsWith("//") && !includes("\\")`) per the OWASP Unvalidated Redirects and Forwards Cheat Sheet; `frame-ancestors 'none'` on standalone pages per W3C CSP Level 3; Public vs Private standalone access without shared passcodes settled in [P2](../phases/P2.md).

### Normal path

1. **Listing, reloading, and bumping past conversations (`GET /widget/api/conversations` & `GET /widget/api/conversations/{id}/messages`)**
   - *Input:* An admitted caller (`EndUserCaller` or `AnonymousCaller`) starts conversation `C1` (`"First question"`), later starts `C2` (`"Second question"`), and then sends a follow-up question in `C1`.
   - *Result:* Sending the follow-up question updates `C1.updated_at`, so `GET /widget/api/conversations?limit=50` returns `[C1, C2]` (`id`, `title`, `created_at`, `updated_at`, newest `updated_at` first). `GET /widget/api/conversations/{C1.id}/messages` returns `C1` and its turns in chronological order (`created_at ASC, id ASC`), each carrying `run_id`, `query`, `answer`, `status`, `error_code`, `sources` (empty when the app's retrieval settings hide sources), and `created_at`. If the newest turn is still `pending` or `running`, the client reconnects to `GET /widget/api/runs/{run_id}/events` to stream the rest of the answer.

2. **Deleting a conversation (`DELETE /widget/api/conversations/{id}`)**
   - *Input:* Admitted caller calls `DELETE /widget/api/conversations/{C1.id}`.
   - *Result:* Deletes `C1` (`ON DELETE CASCADE` removes its `messages` and `message_attachments`) and responds `204 No Content`. If `C1` was currently open in the UI, the chat resets to a fresh conversation.

3. **Widget conversation switcher controlled by `history_enabled`**
   - *Input:* Every deployment has `history_enabled = true` by default (editable per app on `PUT /console/api/apps/{id}` and exposed in `EmbedSettingsResponse`).
   - *Result:* When `history_enabled == true` (including `console` deployments in `ConsoleShell`), `ChatPanel` shows a **History** toggle in its header opening a slide-over drawer to switch or delete past conversations. When an admin sets `history_enabled = false` on a `widget` deployment, the **History** button is hidden in the widget UI and `GET /widget/api/conversations*` refuses listing/reloading past conversations for that deployment with `403` (`history_disabled`), so disabling history is enforced both in UI and on the server.

4. **Public `standalone` deployment at `/s/{code}`**
   - *Input:* Admin configures `/apps/{app_id}`'s **Standalone chat page** (`PUT /console/api/apps/{app_id}/deployments/standalone`) with `{ "enabled": true, "access_mode": "public", "anonymous_role_id": "<R_guest>", "owner_role_id": null, "admin_role_id": null }`. A visitor opens `/s/{code}` in a browser without signing in.
   - *Result:* `GET /widget/api/standalone/{code}` returns `{ "app_name": "...", "deployment_name": "...", "access_mode": "public", "history_enabled": true }`. The browser generates/reads a per-deployment `session_id` in `localStorage` (`harness-standalone-session:{code}`), exchanges it at `POST /widget/api/standalone/{code}/session` for a `SessionResponse` (`AnonymousCaller` with `R_guest` under `(workspace_id, app_id, deployment_id, end_user_id)`), and renders a full-page chat UI with a conversation sidebar, theme toggle, and language switch. Reloading `/s/{code}` in the same browser restores that visitor's conversations.

5. **Private `standalone` deployment at `/s/{code}` with `/sign-in?next=` redirect**
   - *Input:* Admin configures `/apps/{app_id}`'s **Standalone chat page** with `{ "enabled": true, "access_mode": "private", "anonymous_role_id": null, "owner_role_id": "<R_owner>", "admin_role_id": "<R_admin>" }`. An unauthenticated user opens `/s/{code}`.
   - *Result:* `GET /widget/api/standalone/{code}` returns `access_mode = "private"`. Calling `POST /console/api/deployments/standalone/{code}/session` returns `401` (`invalid_session`), so `/s/{code}` redirects to `/sign-in?next=%2Fs%2F{code}`. After signing in with a Agent Harness workspace account (`owner` or `admin`), `/sign-in` validates `next` as a safe internal path and navigates back to `/s/{code}`, which obtains a session bound to `AdminCaller` (`account_id`, `user.name`, `user.email`, and the mapped role `R_owner` or `R_admin`). Signing in from another browser with the same Agent Harness account shows the same `standalone` conversation history, while remaining isolated from `console` and `widget` deployments of the same app.

### Edge cases and errors

6. **Strict cross-user and cross-deployment conversation isolation**
   - *Input:* End user `U1` creates conversation `C1` on deployment `D1`. End user `U2` on `D1` (or the same person admitted on deployment `D2` of the same app) calls `GET /widget/api/conversations`, `GET /widget/api/conversations/{C1.id}/messages`, or `DELETE /widget/api/conversations/{C1.id}`.
   - *Result:* `C1` never appears in their list, and direct `GET .../messages` or `DELETE` returns `404` (`conversation_not_found`).

7. **Open-redirect rejection on `/sign-in?next=`**
   - *Input:* Browser opens `/sign-in?next=https://evil.example`, `/sign-in?next=//evil.example`, or `/sign-in?next=/\evil.example` and signs in.
   - *Result:* Unsafe `next` values are ignored and navigation falls back to `/apps`.

8. **Disabled standalone deployment, mode mismatch, or unmapped workspace role**
   - *Input:*
     - Deployment `S` has `enabled = false` (or `code` belongs to a `widget`/`console` deployment) and a visitor opens `GET /widget/api/standalone/{code}` or `POST .../session`.
     - `S` is `private`, and an attacker calls public `POST /widget/api/standalone/{code}/session`.
     - `S` is `private` with `admin_role_id = null`, and a workspace `admin` signs in and opens `/s/{code}`.
   - *Result:*
     - Disabled or non-standalone `code`: `404` (`unknown_app` / `deployment_not_found`).
     - Calling public session endpoint on a `private` standalone deployment: `403` (`anonymous_access_denied`).
     - Signed-in `admin` whose workspace role is unmapped on a `private` standalone deployment: `403` (`standalone_role_not_mapped`), shown as an accessible notice on `/s/{code}` with a sign-out / switch-account action rather than an infinite redirect loop!
     - Enabling a `public` standalone deployment without `anonymous_role_id`, or enabling a `private` standalone deployment with both `owner_role_id` and `admin_role_id` null: `422` (`invalid_role_mapping`).

9. **Framing protection on `/s/{code}`**
   - *Input:* An external site embeds `<iframe src="https://chat.example/s/{code}">`.
   - *Result:* `web/src/proxy.ts` sets `Content-Security-Policy: frame-ancestors 'none'` on `/s/:code`, blocking framing in all browsers.

## 3. Access and limits

- **Conversation endpoints (`/widget/api/conversations*`):** Require `WidgetCallerDep` (`ChatCaller`), scoped by `(workspace_id, app_id, deployment_id, end_user_id)`, and check `deployment.history_enabled == true`. `limit` defaults to `50` (`1..100`).
- **Standalone public endpoints (`/widget/api/standalone/{code}*`):** Only match enabled `kind == "standalone"` deployments; public session exchange additionally requires `anonymous_enabled == true` and `32 <= len(session_id) <= 128` (the session id unlocks the visitor's history, so it must be unguessable; the browser sends `crypto.randomUUID()`).
- **Standalone private & config endpoints (`/console/api/apps/{app_id}/deployments/standalone`, `/console/api/deployments/standalone/{code}/session`):** Require `AdminCaller` (`owner` or `admin`) scoped to `caller.workspace_id`.

## 4. Not in this step

- Creating multiple `standalone` deployments on a single app from the UI (Step 7's full Deployments table; the database already allows multiple `standalone` rows per app, while Step 4's quick panel configures the app's primary `standalone` deployment).
- Renaming or pinning conversations from the end-user UI (deferred).
- External OIDC/SSO sign-in directly on `standalone` deployments (listed under Later in `P2.md`).
- Headless `/v1` API (Step 5) and rate limits (Step 6).

## 5. Open questions

None.
