# UI-01: Progressive disclosure in the Admin UI

## 1. Goal

Show each screen's common settings first and fold the rest under **Advanced**, so a new admin can set up an app without meeting JWTs, conditions, or role mappings. Planned in the UI refactor plan v2 (owner's answers of 2026-12-11), points 1 to 4.

## 2. Behavior

Sources: progressive disclosure as described by the Nielsen Norman Group; the basic/advanced split of Vercel project settings and Intercom messenger settings; our own choice for which fields count as advanced.

### Deployment page

1. **One page instead of tabs**
   - *Input:* Admin opens a `widget` deployment that has no signing key, no JWKS URL, and `role_match_mode = "direct"`.
   - *Result:* The page shows General, anonymous access, and the quick start (HTML snippet) open. **Advanced** is closed and holds host sign-in, signing keys, role mapping, token snippets, the token inspector, the site key, limits, history, the setup prompt to copy, and delete.
2. **Advanced opens when it is used**
   - *Input:* The same deployment has a signing key, a JWKS URL, or `role_match_mode = "explicit"`.
   - *Result:* **Advanced** is open on load. When readiness also reports `deployment_role_unready` or `widget_no_entry` for this deployment, its header shows a **Needs attention** badge.
3. **API deployment**
   - *Input:* Admin opens an `api` deployment.
   - *Result:* Basic shows General, API keys, and the quick start with curl, curl with streaming, Node.js, and Python tabs. Token snippets and the token inspector are under Advanced.
4. **Folded fields still save.** Fields inside a closed Advanced section stay mounted and are sent with their form.

### Tool policy

5. *Input:* Admin edits a tool's policy. *Result:* Each role shows only its mode (allow, ask, deny); the approver shows when a role asks. Conditions per asking role, the approval wait and its timeout action, and the call limits are under **Advanced**, open on load when any of them is set. Submitting an incomplete condition opens Advanced so the error is visible.

### Knowledge access from the app page

6. **Granting readers without replacing them**
   - *Input:* An app's knowledge base `KB1` is readable by role `staff`. Admin ticks the app's role `guest` under `KB1` on the app's Knowledge panel and presses **Grant read access**, which calls `POST /console/api/knowledge-bases/{KB1}/roles/grant` with `{"role_ids": ["<guest>"]}`.
   - *Result:* `200 OK`; `KB1` is readable by `staff` and `guest`. Granting a role that already reads it changes nothing. An unknown role fails with `422` (`unknown_roles`), as for the full replace.
   - When the app has one role, it is ticked already. **Manage all access** links to the knowledge base's own access page.
7. **Creating a base from the app page** offers the same role choice; the chosen roles are granted right after the base is created.

### Creating an app

8. **A new app can chat at once**
   - *Input:* Admin creates app `Support` in the Create App dialog. The model field is preselected with the first configured provider. The web sends `starter_prompt`, a short prompt from its own translations in the admin's language.
   - *Result:* The app has one role named `default` whose prompt is `starter_prompt`, published as version 1 by the admin, in the same transaction. The admin lands on the app's Roles page. A blank or missing `starter_prompt` creates no role; a too long one fails with `422` and creates nothing.
9. **One role, no table**
   - *Input:* Admin opens the Roles page of an app with exactly one role.
   - *Result:* The page shows that role's model, prompt editor, and history directly, and an **Add a second role** button below. With none or several roles, the page lists them as before.

## 3. Access and limits

Workspace `owner` and `admin`, as for every console endpoint. The grant endpoint is scoped to `caller.workspace_id`; another workspace's ids are `404`.

## 4. Not in this step

A workspace default chat model; changing the widget's anonymous default (it stays off); the Setup Agent, which needs P4-02.

## 5. Open questions

None.
