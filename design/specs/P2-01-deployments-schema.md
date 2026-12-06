# P2-01: Deployments, channel-neutral caller, and schema migration

## 1. Goal

Introduce the `deployments` and `message_attachments` tables, scope end users, conversations, and messages by deployment behind a channel-neutral `ChatCaller`, and migrate existing apps' widget settings onto a default `widget` deployment without breaking current embeds or the Admin UI ([P2 step 1](../phases/P2.md#1-deployments-channel-neutral-caller-and-schema-migration)).

## 2. Behavior

Sources: multi-surface separation from established platforms (`sites` and `api_tokens` generalized into per-app deployments, our choice); attachment join table modeled on established platforms' `message_files` joined to P1's `files` table; owner-chain scoping and ID-based role references from our [database schema](../../docs/BACKEND_DATABASE_SCHEMA.md) and [SQLAlchemy](../../docs/BACKEND_SQLALCHEMY.md) rules.

### Normal path

1. **Migrating an existing app with widget settings, end users, and conversations**
   - *Input:* Database has app `A` (`app_code = "OGSNfIENJTcm"`, `site_key = "pk_abc"`, `allowed_origins = ["http://localhost:8080"]`, `anonymous_enabled = true`, `anonymous_role = "guest"`, `jwks_url = "https://host/.well-known/jwks.json"`), two `end_users` on `A`, one `conversation`, and two `messages`.
   - *Result:* Running `alembic upgrade head` creates one `deployments` row for `A` with `kind = "widget"`, `name = "Web widget"`, `code = "OGSNfIENJTcm"`, `enabled = true`, `site_key = "pk_abc"`, `anonymous_role_id` pointing at `guest`'s `app_roles.id`, and the copied origin and JWT fields; backfills `deployment_id` on `A`'s `end_users`, `conversations` (with `title` populated from each conversation's earliest message query, truncated to 120 characters), and `messages`; and drops the migrated widget-only columns from `apps`. Running `alembic downgrade -1` restores those columns and values on `apps`.

2. **Creating, reading, updating, and rotating keys through existing `/console/api/apps` endpoints**
   - *Input:* Admin calls `POST /console/api/apps` with `{ "name": "Support" }`, then `PUT /console/api/apps/{id}` with `allowed_origins` and `anonymous_role`, then `POST /console/api/apps/{id}/site-key`.
   - *Result:* `POST` creates both the `apps` row and its default `widget` deployment (`enabled = true`, random 12-char `code` and `pk_…` `site_key`). `GET /console/api/apps`, `GET /console/api/apps/{id}`, `PUT`, and `POST .../site-key` return the exact same `AppResponse` shape as in P1 by reading and updating the app's primary `widget` deployment, keeping the Admin UI working unchanged until Step 7.

3. **Widget admission and chat over `ChatCaller` (`dep` claim in session token)**
   - *Input:* A host page embeds `appCode = "OGSNfIENJTcm"`, exchanges a host JWT or anonymous `siteKey` at `/widget/api/session*`, and posts `"How many leave days do I get?"` to `POST /widget/api/chat` with `conversation_id = null`.
   - *Result:* Admission looks up the enabled `widget` deployment with `code == "OGSNfIENJTcm"`, upserts the `end_users` row under `(workspace_id, deployment_id, subject)`, and issues a widget token carrying `"dep": "<deployment_id>"`. Decoding yields a `ChatCaller` (`EndUserCaller` or `AnonymousCaller`) with `deployment_id`. `ChatService.start` creates a `conversations` row with `deployment_id` and `title = "How many leave days do I get?"` and a `messages` row with `deployment_id`, then streams the answer as before.

4. **Isolating end users and conversations across two deployments of the same app**
   - *Input:* App `A` has two `widget` deployments `D1` and `D2`. External subject `"user-42"` is admitted on `D1` (receiving token `T1` and starting conversation `C1`) and also admitted on `D2` (receiving token `T2`).
   - *Result:* Two distinct `end_users` rows exist (`(D1, "user-42")` and `(D2, "user-42")`). Calling `POST /widget/api/chat` with `conversation_id = C1` using `T2`, or calling `GET /widget/api/runs/{run_id}` / `POST .../stop` for a `D1` run using `T2`, fails with `404` (`not_found` / `conversation_not_found`), because every owner-chain query filters by `(workspace_id, app_id, deployment_id, end_user_id)`.

5. **Recording message attachments in persistence**
   - *Input:* `ConversationStore.create_run` is called with attachment `file_id`s `[F1, F2]` belonging to the same `workspace_id`.
   - *Result:* `message_attachments` stores `(message_id, F1, position=0)` and `(message_id, F2, position=1)`, and loading the run/message returns those ordered `file_id`s. (Chat HTTP endpoints do not accept user-uploaded attachments yet; `ChatRunService` ignores attachments in model prompts in this phase.)

### Edge cases and errors

6. **Disabled deployment**
   - *Input:* Deployment `D1` (`code = "OGSNfIENJTcm"`) has `enabled = false`. A browser requests `GET /widget/api/apps/OGSNfIENJTcm`, `POST /widget/api/session`, or `POST /widget/api/session/anonymous`.
   - *Result:* Rejected with `404` and error code `unknown_app` (same as a nonexistent code, so disabled deployments are not enumerable; framing also falls back to `frame-ancestors 'none'`).

7. **Old widget token missing the `dep` claim (or carrying a deleted deployment)**
   - *Input:* A browser sends a pre-upgrade bearer widget token without `"dep"` to `POST /widget/api/chat`.
   - *Result:* Rejected with `401` (`invalid_widget_token`); per `docs/WIDGET_EMBED.md`, the widget automatically requests a fresh session once and retries.

8. **Deleting a role used as a deployment's anonymous role**
   - *Input:* Admin calls `DELETE /console/api/apps/roles/{role_id}` while any deployment of the app references `role_id` as `anonymous_role_id`.
   - *Result:* Refused with `409` (`conflict` / `RoleInUseError`: `"This role is the anonymous role of the app. Choose another anonymous role first."`), enforced both in service validation and by `ON DELETE RESTRICT` on `deployments.anonymous_role_id`.

9. **Long or multiline first question for conversation `title`**
   - *Input:* New conversation starts with a 500-character multiline question `"  First line here\nSecond line..."`.
   - *Result:* `conversations.title` stores `"First line here"` (first non-empty line after NFC/whitespace normalization, truncated to 120 characters).

10. **Deleting a file attached to a message vs deleting a conversation/app**
    - *Input:* Deleting a `conversations` or `apps` row cascades to `messages` and `message_attachments` (`ON DELETE CASCADE`). Attempting to delete a `files` row still referenced by `message_attachments` is blocked by `ON DELETE RESTRICT` until the message is removed.

## 3. Access and limits

- **Console endpoints (`/console/api/apps*`):** `AdminCaller` (`owner` or `admin`) scoped to `caller.workspace_id`. Cross-workspace IDs behave as missing (`404`).
- **Widget endpoints (`/widget/api/*`):** Public lookup by `deployments.code` only for `kind == "widget"` and `enabled == true`; all subsequent operations require a valid `ChatCaller` token scoped to `(workspace_id, app_id, deployment_id, end_user_id)`.
- **Suggested defaults and bounds:**
  - `deployments.code`: 12 URL-safe alphanumeric characters, globally unique.
  - `conversations.title`: up to 120 characters (column `String(255)`).
  - `DeploymentKind` enum values defined up front: `widget`, `console`, `standalone`, `api` (stored via portable `EnumText`).

## 4. Not in this step

- Console CRUD endpoints for managing multiple deployments per app (come with Steps 3–5 and Step 7).
- Static `ES256` signing keys, role mapping, and the dry-run token inspector (Step 2).
- `console` deployment session exchange and `ConsoleShell` wiring (Step 3).
- Conversation list/history HTTP endpoints and the `standalone` chat page (Step 4).
- Headless `/v1` API and hashed API keys (Step 5).
- Rate limiting (Step 6).
- Uploading chat attachments from end-user endpoints or passing attachments to models (deferred past P2).

## 5. Open questions

None.
