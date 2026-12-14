# P2-03: `console` deployment for the Admin UI

## 1. Goal

Add the `console` deployment kind (at most one enabled per workspace, mapping workspace roles `owner` and `admin` to app roles), console session exchange bound to `AdminCaller` (`account_id`, `name`, `email`), automatic `frame-ancestors 'self'` framing on the Admin UI origin, a Console Assistant configuration panel on the app detail page, and wire `ConsoleWidget` in `ConsoleShell` to use the active `console` deployment instead of the first anonymous app ([P2 step 3](../phases/P2.md#3-console-deployment-for-the-admin-ui)).

## 2. Behavior

Sources: host-mediated iframe session handoff (`getSession` over `postMessage` keeping the `(widget)` bundle free of console cookies/CSRF) modeled on Apache Superset's `@superset-ui/embedded-sdk` (`fetchGuestToken`); `Content-Security-Policy: frame-ancestors 'self'` per W3C CSP Level 3; atomic single-active deployment switching per workspace modeled on Vercel's active production target and Intercom's active messenger configuration; `end_users.account_id` binding settled in [P2](../phases/P2.md).

### Normal path

1. **Configuring and enabling a `console` deployment on an app**
   - *Input:* App `A1` has roles `owner_assistant` (`R1`) and `admin_assistant` (`R2`). Admin calls `PUT /console/api/apps/{A1.id}/deployments/console` (or saves the **Admin console** panel on `/apps/{A1.id}`) with:
     ```json
     {
       "enabled": true,
       "owner_role_id": "<R1>",
       "admin_role_id": "<R2>"
     }
     ```
   - *Result:* Creates (or updates) `A1`'s single `console` deployment (`kind = "console"`, `name = "Admin console"`, 12-char `code`, `site_key = null`, `allowed_origins = []`, `role_match_mode = "explicit"`) and replaces its `deployment_role_mappings` rows (`"owner" -> R1`, `"admin" -> R2`). Responds `200 OK` with `DeploymentResponse`, and `GET /console/api/apps/{A1.id}/deployments` includes this `console` deployment alongside `A1`'s `widget` deployment.

2. **Switching the active `console` deployment across apps in the workspace**
   - *Input:* `A1`'s `console` deployment is currently `enabled = true`. Admin calls `PUT /console/api/apps/{A2.id}/deployments/console` with `{ "enabled": true, "owner_role_id": "<R3>", "admin_role_id": null }`.
   - *Result:* Under a `SELECT ... FOR UPDATE` lock on the `workspaces` row (and enforced on PostgreSQL by a partial unique index `uq_deployments_workspace_active_console` on `(workspace_id) WHERE kind = 'console' AND enabled = true`), `A1`'s `console` deployment is automatically set to `enabled = false` and `A2`'s `console` deployment becomes `enabled = true` in the same transaction. `ConsoleWidget` destroys `A1`'s iframe and mounts `A2`'s iframe.

3. **Active console lookup filtered by the signed-in admin's workspace role (`GET /console/api/deployments/console/active`)**
   - *Input:* `A2`'s active `console` deployment maps `"owner" -> R3` and leaves `"admin"` unmapped (`null`). Both the workspace `owner` and a workspace `admin` call `GET /console/api/deployments/console/active`.
   - *Result:* Always responds `200 OK`. For `owner`, returns `{ "deployment": { "id": "<D2>", "app_id": "<A2>", "app_name": "...", "code": "<code2>", "role": "<R3.name>" } }`. For `admin` (or when no `console` deployment is enabled in the workspace), returns `{ "deployment": null }`, so `ConsoleWidget` renders nothing without noisy `404` requests.

4. **Issuing a short-lived session bound to `AdminCaller` (`POST /console/api/deployments/console/session`)**
   - *Input:* Signed-in `owner` (`account_id = Acc1`, `name = "Owner"`, `email = "owner@example.com"`) calls `POST /console/api/deployments/console/session` with their admin session cookie and `X-CSRF-Token`.
   - *Result:* Verifies `Acc1` is an active member of `caller.workspace_id`, maps `caller.role` (`"owner"`) via `D2`'s `deployment_role_mappings` to `R3`, upserts `end_users` under `(workspace_id, D2.id, subject = "account:<Acc1>")` with `account_id = Acc1` and `is_anonymous = false`, and returns `SessionResponse` (`token`, `expires_in`, `caller` with `kind = "user"`, `roles = [R3.name]`, `attributes = {"id": "<Acc1>", "name": "Owner", "email": "owner@example.com"}`). Conversations and messages created with this token are isolated to `(workspace_id, D2.id, end_user_id)`.

5. **Same-origin framing (`frame-ancestors 'self'`) and `postMessage` session handoff**
   - *Input:* `ConsoleWidget` loads `/embed.js` and calls `HarnessChat.init({ appCode: D2.code, getSession })`, which mounts `/chat/<D2.code>` in an iframe on the Admin UI origin.
   - *Result:* `GET /widget/api/apps/{D2.code}` returns `allowed_origins = []`, `allow_same_origin = true`, `anonymous_enabled = false`, `host_sign_in = false`, `console_sign_in = true`. `web/src/proxy.ts` sets `Content-Security-Policy: frame-ancestors 'self'` (blocking all external framing without manual origin entry). `useHostBridge` accepts `window.location.origin`, requests sessions via `harness:session-request` → `getSession()` → `harness:session` (renewing 60 seconds before expiry through `auth-fetch.ts`), and destroys the iframe on sign-out or deployment switch.

### Edge cases and errors

6. **Unauthenticated caller, missing active deployment, or unmapped workspace role on `POST /console/api/deployments/console/session`**
   - *Input:* Request without a valid admin session cookie (or missing `X-CSRF-Token`), or when no `console` deployment is enabled, or from a signed-in `admin` whose workspace role is unmapped on the active `console` deployment.
   - *Result:* Missing/expired session fails with `401` (`invalid_session`); missing CSRF fails with `403` (`csrf_failed`); no enabled `console` deployment fails with `404` (`deployment_not_found`); unmapped workspace role fails with `403` (`console_role_not_mapped`).

7. **Public `/widget/api/session*` endpoints reject `console` deployment codes**
   - *Input:* External caller posts `{ "app_code": D2.code, ... }` to `POST /widget/api/session` or `POST /widget/api/session/anonymous`.
   - *Result:* Rejected with `404` (`unknown_app`), because public widget session issuance only admits `kind == "widget"` deployments.

8. **Invalid `console` deployment configuration**
   - *Input:* Admin calls `PUT /console/api/apps/{app_id}/deployments/console` with `enabled = true` and both `owner_role_id = null` and `admin_role_id = null`, or passes a `role_id` from another app, or calls generic signing-key / JWT `verify-token` endpoints on a `console` deployment.
   - *Result:* Enabling without at least one mapped workspace role fails with `422` (`invalid_role_mapping`); unknown/cross-app `role_id` fails with `422` (`unknown_roles`); calling `POST .../signing-keys`, `PUT .../role-mapping`, or `POST .../verify-token` on a `console` deployment fails with `422` (`invalid_deployment_kind`) since `console` deployments never use external JWTs.

9. **Deleting a mapped app role**
   - *Input:* Admin deletes `R3` (`DELETE /console/api/apps/roles/{R3}`) while `A2`'s `console` deployment maps `"owner" -> R3` and leaves `"admin"` unmapped.
   - *Result:* `ON DELETE CASCADE` removes `"owner" -> R3`; `GET /console/api/deployments/console/active` returns `{ "deployment": null }` and `POST .../console/session` returns `403` (`console_role_not_mapped`) until a valid role is configured.

## 3. Access and limits

- **Console configuration & session endpoints (`/console/api/apps/{app_id}/deployments/console`, `/console/api/deployments/console/*`):** Require `AdminCaller` (`owner` or `admin`) scoped to `caller.workspace_id`. Cross-workspace IDs return `404`.
- **Public embed settings (`GET /widget/api/apps/{app_code}`):** Serves enabled `widget` and `console` deployments (exposing only non-secret framing/mode booleans); `/widget/api/session*` remains restricted to enabled `widget` deployments.
- **Cardinality:** At most 1 `console` deployment row per app (`uq_deployments_workspace_app_console` partial index on PostgreSQL + locked upsert in service/repository) and at most 1 enabled `console` deployment per workspace (`uq_deployments_workspace_active_console` partial index on PostgreSQL + `SELECT ... FOR UPDATE` on `workspaces`).

## 4. Not in this step

- Reloading past conversation history in the widget / `ConsoleWidget` (Step 4).
- `standalone` chat page `/s/{code}` (Step 4).
- Headless `/v1` API and API keys (Step 5), rate limits (Step 6), and the full multi-deployment UI for `widget`/`standalone`/`api` + Web Crypto keygen + Token Inspector UI (Step 7).
- Setup Agent tools inside the `console` deployment (P6).

## 5. Open questions

None.
